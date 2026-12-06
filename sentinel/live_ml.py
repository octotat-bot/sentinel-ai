"""M03b: train and evaluate online-style alerts on measured local HTTP telemetry.

All predictions use only completed workload batches and a fixed healthy warm-up.
Injection metadata is used for labels and evaluation, never as model features.
"""
import argparse
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import average_precision_score, precision_recall_fscore_support
from sklearn.model_selection import train_test_split

from .live import SERVICES, DEPENDENCIES, METRIC_FIELDS

OWN = ["count_ratio", "error_delta", "latency_ratio", "p95_ratio",
       "no_traffic", "latency_missing", "count_change", "error_change",
       "latency_change"]
GRAPH = [f"{direction}_{metric}_max" for direction in ("dep", "caller")
         for metric in ("error_delta", "latency_ratio", "no_traffic")]
GLOBAL = [f"{metric}_{stat}" for metric in OWN for stat in ("max","mean","min")]


def features(raw, calibration=3):
    """Create causal features without reading incident metadata."""
    if calibration < 2:
        raise ValueError("calibration must be >= 2")
    required = {"episode","tick","service",*METRIC_FIELDS}
    if not required.issubset(raw.columns):
        raise ValueError("missing required telemetry columns")
    if raw.duplicated(["episode","tick","service"]).any():
        raise ValueError("duplicate telemetry")
    raw = raw.sort_values(["episode","tick","service"])
    frames = []
    for episode, ep in raw.groupby("episode"):
        ticks = sorted(ep.tick.unique())
        if ticks != list(range(len(ticks))) or len(ticks) <= calibration:
            raise ValueError("expected contiguous ticks starting at zero")
        if any(set(g.service) != set(SERVICES) for _,g in ep.groupby("tick")):
            raise ValueError("incomplete service snapshot")
        for service, s in ep.groupby("service"):
            s = s.sort_values("tick").reset_index(drop=True)
            b = s.iloc[:calibration]
            if (b.request_count <= 0).any() or b.latency_mean_ms.isna().any() or b.latency_p95_ms.isna().any():
                raise ValueError("healthy calibration requires observed traffic")
            count = s.request_count / max(float(b.request_count.median()),1.)
            error = (s.error_rate - float(b.error_rate.median())).fillna(0.)
            lat = (s.latency_mean_ms / max(float(b.latency_mean_ms.median()),.1)).fillna(0.)
            p95 = (s.latency_p95_ms / max(float(b.latency_p95_ms.median()),.1)).fillna(0.)
            f = s[["episode","tick","service"]].copy()
            f["count_ratio"] = count.clip(0,20)
            f["error_delta"] = error.clip(-1,1)
            f["latency_ratio"] = lat.clip(0,100)
            f["p95_ratio"] = p95.clip(0,100)
            f["no_traffic"] = (s.request_count == 0).astype(int)
            f["latency_missing"] = s.latency_mean_ms.isna().astype(int)
            for k, source in [("count_change","count_ratio"),("error_change","error_delta"),
                              ("latency_change","latency_ratio")]:
                f[k] = f[source].diff().fillna(0.)
            frames.append(f.iloc[calibration:].copy())
    if not frames:
        raise ValueError("no scored windows")
    out = pd.concat(frames,ignore_index=True)
    look = out.set_index(["episode","tick","service"])
    for direction in ("dep","caller"):
        for metric in ("error_delta","latency_ratio","no_traffic"):
            values = np.zeros(len(out))
            for service in SERVICES:
                peers = DEPENDENCIES[service] if direction=="dep" else tuple(
                    x for x in SERVICES if service in DEPENDENCIES[x])
                mask = out.service == service
                sub = out.loc[mask]
                if peers:
                    cols = [look[metric].reindex(pd.MultiIndex.from_arrays(
                        [sub.episode,sub.tick,[p]*len(sub)])).to_numpy() for p in peers]
                    values[mask.to_numpy()] = np.max(cols,axis=0)
            out[f"{direction}_{metric}_max"] = values
    if not np.isfinite(out[OWN+GRAPH].to_numpy()).all():
        raise ValueError("non-finite model inputs")
    return out


def global_features(rows):
    f = rows.groupby(["episode","tick"])[OWN].agg(["max","mean","min"])
    f.columns = [f"{a}_{b}" for a,b in f.columns]
    return f.reset_index()


def split_manifest(manifest, seed):
    m = pd.DataFrame(manifest).sort_values("episode")
    if m.episode.duplicated().any() or len(m)<45:
        raise ValueError("collect >=45 independent episodes; no duplicate episode IDs")
    if set(m.fault) != {"none","delay","error"} or m.fault.value_counts().min()<10:
        raise ValueError("need >=10 episodes of each scenario")
    train, rest = train_test_split(m,test_size=.4,random_state=seed,stratify=m.fault)
    val, test = train_test_split(rest,test_size=.5,random_state=seed,stratify=rest.fault)
    return [sorted(x.episode.astype(int).tolist()) for x in (train,val,test)]


def attach_labels(rows, manifest):
    m = pd.DataFrame(manifest)
    if set(rows.episode) != set(m.episode) or m.episode.duplicated().any():
        raise ValueError("telemetry and incident manifest do not match")
    d = rows.merge(m,on="episode",validate="many_to_one")
    d["active"] = ((d.tick>=d.onset_tick)&(d.tick<d.recovery_tick)).astype(int)
    d["is_root"] = (d.active.eq(1)&d.service.eq(d.root)).astype(int)
    return d


def first_alerts(ticks, threshold, persistence=2):
    """Emit the first alert after consecutive above-threshold observed ticks."""
    if persistence < 1:
        raise ValueError("persistence must be positive")
    output = {}
    for episode, e in ticks.groupby("episode"):
        streak = 0
        for row in e.sort_values("tick").itertuples():
            streak = streak+1 if row.score>=threshold else 0
            if streak>=persistence:
                output[int(episode)] = int(row.tick)
                break
    return output


def event_metrics(ticks, manifest, threshold, persistence):
    alerts = first_alerts(ticks,threshold,persistence)
    records = []
    for m in manifest:
        ep=int(m["episode"])
        t=alerts.get(ep)
        if m["root"] is None:
            status="healthy_alert" if t is not None else "healthy_clear"
        elif t is None:
            status="missed"
        elif t<m["onset_tick"]:
            status="early_alert"
        elif t>=m["recovery_tick"]:
            status="late_alert"
        else:
            status="detected"
        records.append({"episode":ep,"first_alert":t,"status":status,
                        "delay_ticks":t-m["onset_tick"] if status=="detected" else None})
    counts={k:sum(r["status"]==k for r in records) for k in
            ("healthy_alert","healthy_clear","missed","early_alert","late_alert","detected")}
    tp=counts["detected"]
    fp=counts["healthy_alert"]+counts["early_alert"]+counts["late_alert"]
    fn=counts["missed"]+counts["early_alert"]+counts["late_alert"]
    delay=[r["delay_ticks"] for r in records if r["status"]=="detected"]
    return {**counts,"event_precision":tp/(tp+fp) if tp+fp else 0.,
            "event_recall":tp/(tp+fn) if tp+fn else 0.,
            "event_f1":2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else 0.,
            "median_detection_delay_ticks":float(np.median(delay)) if delay else None},records


def ranking(rows, records, manifest, models):
    roots={int(m["episode"]):m["root"] for m in manifest if m["root"] is not None}
    results={}
    for name in models:
        ranks=[]
        for event in records:
            if event["status"]!="detected":
                continue
            ep=event["episode"]
            snap=rows[(rows.episode==ep)&(rows.tick==event["first_alert"])].copy()
            snap=snap.sort_values([name,"service"],ascending=[False,True])
            ranks.append(list(snap.service).index(roots[ep])+1)
        n=len(roots); d=len(ranks)
        results[name]={"fault_episodes":n,"ranked_episodes":d,
                       "top1_end_to_end":sum(r==1 for r in ranks)/n if n else None,
                       "top3_end_to_end":sum(r<=3 for r in ranks)/n if n else None,
                       "mrr_end_to_end":sum(1/r for r in ranks)/n if n else None,
                       "top1_conditional_on_detection":sum(r==1 for r in ranks)/d if d else None}
    return results


def fit_forest(x,y,seed):
    if len(set(y))!=2:
        raise ValueError("training labels must contain both classes")
    model=RandomForestClassifier(n_estimators=180,max_depth=8,min_samples_leaf=3,
                                 class_weight="balanced",random_state=seed,n_jobs=1)
    return model.fit(x,y)


def run(data="artifacts/live_full", out="artifacts/live_ml", seed=42, calibration=3):
    source=Path(data); out=Path(out); out.mkdir(parents=True,exist_ok=True)
    manifest=json.loads((source/"incidents.json").read_text())
    if any(m["root"] is not None and (m["onset_tick"]<calibration or
           m["recovery_tick"]<=m["onset_tick"]) for m in manifest):
        raise ValueError("calibration must finish before injection")
    groups=split_manifest(manifest,seed)
    rows=attach_labels(features(pd.read_csv(source/"telemetry.csv"),calibration),manifest)
    ticks=global_features(rows).merge(rows.groupby(["episode","tick"]).active.max().reset_index(),
                                    on=["episode","tick"],validate="one_to_one")
    tr,va,te=[ticks[ticks.episode.isin(g)].copy() for g in groups]
    detector=fit_forest(tr[GLOBAL],tr.active,seed)
    for part in (va,te):
        part["score"]=detector.predict_proba(part[GLOBAL])[:,1]
    vm=[m for m in manifest if m["episode"] in groups[1]]
    tm=[m for m in manifest if m["episode"] in groups[2]]
    # Threshold and persistence are selected exclusively on validation episodes.
    configs=[]
    for threshold in np.linspace(.1,.9,17):
        for persistence in (1,2,3):
            metrics,_=event_metrics(va,vm,float(threshold),persistence)
            configs.append((metrics["event_f1"],-metrics["healthy_alert"],
                            -metrics["early_alert"],float(threshold),persistence))
    _,_,_,threshold,persistence=max(configs)
    val_metrics,_=event_metrics(va,vm,threshold,persistence)
    test_metrics,records=event_metrics(te,tm,threshold,persistence)
    p,r,f,_=precision_recall_fscore_support(te.active,te.score>=threshold,
                                            average="binary",zero_division=0)
    rank_train=rows[rows.episode.isin(groups[0]) & rows.active.eq(1)]
    own=fit_forest(rank_train[OWN],rank_train.is_root,seed)
    graph=fit_forest(rank_train[OWN+GRAPH],rank_train.is_root,seed)
    test_rows=rows[rows.episode.isin(groups[2])].copy()
    test_rows["service_only_rf"]=own.predict_proba(test_rows[OWN])[:,1]
    test_rows["graph_features_rf"]=graph.predict_proba(test_rows[OWN+GRAPH])[:,1]
    # Heuristic is fixed before looking at test data.
    test_rows["heuristic"]=test_rows.error_delta.clip(lower=0)*3 + np.log1p(
        (test_rows.latency_ratio-1).clip(lower=0))
    report={"dataset":"measured local HTTP fault injection; fixed topology",
            "seed":seed,"episodes":dict(zip(("train","validation","test"),map(len,groups))),
            "calibration_ticks":calibration,"threshold":threshold,"persistence":persistence,
            "validation_alerts":val_metrics,"test_alerts":test_metrics,
            "test_tick_detection_before_persistence":{"precision":float(p),"recall":float(r),
                "f1":float(f),"average_precision":float(average_precision_score(te.active,te.score))},
            "test_root_ranking":ranking(test_rows,records,tm,
                ("heuristic","service_only_rf","graph_features_rf")),
            "test_fault_roots":sorted({m["root"] for m in tm if m["root"] is not None}),
            "limitations":"Known healthy calibration; batch ticks are not seconds; single injected fault; fixed topology; offline replay of causal features, no streaming API yet."}
    (out/"evaluation.json").write_text(json.dumps(report,indent=2)+"\n")
    (out/"test_alerts.json").write_text(json.dumps(records,indent=2)+"\n")
    (out/"splits.json").write_text(json.dumps(dict(zip(("train","validation","test"),groups)),indent=2)+"\n")
    te.to_csv(out/"test_scores.csv",index=False)
    joblib.dump({"detector":detector,"service_ranker":own,"graph_ranker":graph,
                 "global_features":GLOBAL,"own_features":OWN,"graph_features":GRAPH,
                 "threshold":threshold,"persistence":persistence,"calibration":calibration},out/"models.joblib")
    print(json.dumps(report,indent=2))
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data",default="artifacts/live_full")
    parser.add_argument("--out",default="artifacts/live_ml")
    parser.add_argument("--seed",type=int,default=42)
    parser.add_argument("--calibration",type=int,default=3)
    run(**vars(parser.parse_args()))
