"""M04: compare directed message passing with a graph-free neural ranker.

Use the existing, frozen M03 detector and split. M03 test results have already
been observed, so its test set is exploratory. Optional new capture provides
a separate holdout, never used for normalization, fitting or early stopping.
"""
import argparse
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import torch
from torch import nn

from .live import SERVICES, DEPENDENCIES
from .live_ml import OWN, GRAPH, GLOBAL, features, attach_labels, global_features, event_metrics, ranking

SEEDS = (7,17,42)


def adjacency():
    # D[i,j] = i calls j. C[i,j] = j calls i.
    d = torch.zeros(len(SERVICES),len(SERVICES))
    for i,s in enumerate(SERVICES):
        for dep in DEPENDENCIES[s]:
            d[i,SERVICES.index(dep)] = 1
    c = d.T.contiguous()
    return d/d.sum(1,keepdim=True).clamp_min(1), c/c.sum(1,keepdim=True).clamp_min(1)


class RankNet(nn.Module):
    """Shared node encoder, two directed message-passing rounds, one logit per node.

    The graph-free control has identical layer widths, but no neighbor input.
    No service IDs, injection labels or timestamps enter the network.
    """
    def __init__(self, width=32, graph=True):
        super().__init__()
        self.graph = graph
        self.encoder = nn.Sequential(nn.Linear(len(OWN),width),nn.ReLU())
        self.layers = nn.ModuleList([nn.Linear(width*3,width) for _ in range(2)])
        self.head = nn.Linear(width,1)
        d,c = adjacency()
        self.register_buffer("dependencies",d)
        self.register_buffer("callers",c)

    def forward(self,x):
        h = self.encoder(x)
        for layer in self.layers:
            if self.graph:
                d = self.dependencies @ h
                c = self.callers @ h
            else:
                d = c = torch.zeros_like(h)
            h = h + torch.relu(layer(torch.cat((h,d,c),dim=-1)))
        return self.head(h).squeeze(-1)


def snapshots(rows, active_only=False):
    if active_only:
        rows=rows[rows.active.eq(1)]
    xs,ys,keys=[],[],[]
    for (episode,tick), g in rows.groupby(["episode","tick"],sort=True):
        g=g.set_index("service").reindex(SERVICES)
        x=g[OWN].to_numpy(np.float32)
        if not np.isfinite(x).all():
            raise ValueError("invalid or incomplete node features")
        roots=np.flatnonzero(g.is_root.to_numpy()==1) if "is_root" in g else []
        if active_only and len(roots)!=1:
            raise ValueError("training snapshot requires exactly one root")
        xs.append(x); ys.append(int(roots[0]) if len(roots)==1 else -1)
        keys.append((int(episode),int(tick)))
    if not xs:
        raise ValueError("empty snapshots")
    return np.stack(xs),np.array(ys,dtype=np.int64),keys


def fit_network(x,y,vx,vy,graph,seed,epochs=100):
    torch.manual_seed(seed)
    model=RankNet(graph=graph)
    opt=torch.optim.AdamW(model.parameters(),lr=.003,weight_decay=.001)
    loss_fn=nn.CrossEntropyLoss()
    best_loss=float("inf"); best=None; best_epoch=0
    gen=torch.Generator().manual_seed(seed)
    for epoch in range(1,epochs+1):
        model.train()
        for batch in torch.randperm(len(x),generator=gen).split(32):
            opt.zero_grad()
            loss=loss_fn(model(x[batch]),y[batch])
            loss.backward()
            opt.step()
        model.eval()
        with torch.no_grad():
            vl=float(loss_fn(model(vx),vy))
        if vl<best_loss-1e-5:
            best_loss=vl; best_epoch=epoch
            best={k:v.detach().clone() for k,v in model.state_dict().items()}
        if epoch-best_epoch>=15:
            break
    if best is None:
        raise RuntimeError("non-finite validation loss")
    model.load_state_dict(best)
    return model.eval(),{"seed":seed,"best_epoch":best_epoch,"validation_loss":best_loss}


def load_capture(directory,calibration):
    directory=Path(directory)
    manifest=json.loads((directory/"incidents.json").read_text())
    if any(m["root"] is not None and
           (m["onset_tick"]<calibration or m["recovery_tick"]<=m["onset_tick"])
           for m in manifest):
        raise ValueError("invalid calibration/injection timing")
    rows=attach_labels(features(pd.read_csv(directory/"telemetry.csv"),calibration),manifest)
    return rows,manifest


def evaluate_set(rows,manifest,bundle,networks,mean,std):
    ticks=global_features(rows)
    ticks["score"]=bundle["detector"].predict_proba(ticks[GLOBAL])[:,1]
    alerts,records=event_metrics(ticks,manifest,bundle["threshold"],bundle["persistence"])
    rows=rows.copy()
    rows["service_only_rf"]=bundle["service_ranker"].predict_proba(rows[OWN])[:,1]
    rows["graph_features_rf"]=bundle["graph_ranker"].predict_proba(rows[OWN+GRAPH])[:,1]
    rows["heuristic"]=rows.error_delta.clip(lower=0)*3+np.log1p((rows.latency_ratio-1).clip(lower=0))
    x,_,keys=snapshots(rows)
    x=torch.from_numpy((x-mean)/std)
    for name,models in networks.items():
        with torch.no_grad():
            scores=torch.stack([m(x).softmax(-1) for m in models]).mean(0).numpy()
        values=pd.DataFrame([(ep,tick,service,float(scores[i,j]))
                             for i,(ep,tick) in enumerate(keys)
                             for j,service in enumerate(SERVICES)],
                            columns=["episode","tick","service",name])
        rows=rows.merge(values,on=["episode","tick","service"],validate="one_to_one")
    return {"episodes":len(manifest),"alerts":alerts,"ranking":ranking(rows,records,manifest,
            ["heuristic","service_only_rf","graph_features_rf",*networks])}


def run(data="artifacts/live_full", baseline="artifacts/live_ml", out="artifacts/gnn", holdout=None):
    # Tiny CPU models; avoids requiring MPS/GPU and oversubscribing BLAS threads.
    torch.set_num_threads(1)
    baseline=Path(baseline); out=Path(out); out.mkdir(parents=True,exist_ok=True)
    # Only load trusted local joblib files produced by sentinel.live_ml.
    bundle=joblib.load(baseline/"models.joblib")
    splits=json.loads((baseline/"splits.json").read_text())
    groups=[set(splits[k]) for k in ("train","validation","test")]
    rows,manifest=load_capture(data,bundle["calibration"])
    if (groups[0]&groups[1] or groups[0]&groups[2] or groups[1]&groups[2] or
        set(rows.episode)!=set.union(*groups)):
        raise ValueError("capture and frozen baseline splits do not match")
    train=rows[rows.episode.isin(groups[0])]
    val=rows[rows.episode.isin(groups[1])]
    x,y,_=snapshots(train,True)
    vx,vy,_=snapshots(val,True)
    # Fit normalization exclusively on training nodes.
    mean=x.mean(axis=(0,1),keepdims=True)
    std=x.std(axis=(0,1),keepdims=True).clip(min=.01)
    tx=torch.from_numpy((x-mean)/std); ty=torch.from_numpy(y)
    tv=torch.from_numpy((vx-mean)/std); tvy=torch.from_numpy(vy)
    networks={}; history={}
    for name,graph in (("node_mlp",False),("directed_gnn",True)):
        networks[name]=[]; history[name]=[]
        for seed in SEEDS:
            model,info=fit_network(tx,ty,tv,tvy,graph,seed)
            networks[name].append(model); history[name].append(info)
            print(f"{name} seed={seed}: validation loss {info['validation_loss']:.4f}",flush=True)
    def subset(ids):
        return rows[rows.episode.isin(ids)], [m for m in manifest if m["episode"] in ids]
    report={"protocol":"same frozen M03 detector and splits; train-only normalization; validation-loss early stopping; three-seed probability ensemble",
            "train_snapshots":len(x),"validation_snapshots":len(vx),
            "seeds":list(SEEDS),"fit_history":history,
            "validation":evaluate_set(*subset(groups[1]),bundle,networks,mean,std),
            "exploratory_m03_test":evaluate_set(*subset(groups[2]),bundle,networks,mean,std),
            "limitations":"Fixed six-node topology, controlled single faults; M03 test was previously viewed. Neural scores are rankings, not calibrated confidence. Optional holdout changes workload only, not topology or fault families."}
    if holdout:
        if Path(holdout).resolve()==Path(data).resolve():
            raise ValueError("holdout must be an independent capture")
        original=json.loads((Path(data)/"capture.json").read_text())
        fresh=json.loads((Path(holdout)/"capture.json").read_text())
        if original["seed"]==fresh["seed"]:
            raise ValueError("collect the holdout with a distinct seed")
        hr,hm=load_capture(holdout,bundle["calibration"])
        report["independent_capture_holdout"]=evaluate_set(hr,hm,bundle,networks,mean,std)
        report["holdout_capture_seed"]=fresh["seed"]
    torch.save({"mean":torch.from_numpy(mean),"std":torch.from_numpy(std),
                "services":list(SERVICES),"own_features":OWN,
                "models":{name:[m.state_dict() for m in models] for name,models in networks.items()}},
               out/"rankers.pt")
    (out/"evaluation.json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2))
    return report


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data",default="artifacts/live_full")
    p.add_argument("--baseline",default="artifacts/live_ml")
    p.add_argument("--out",default="artifacts/gnn")
    p.add_argument("--holdout",default=None)
    run(**vars(p.parse_args()))
