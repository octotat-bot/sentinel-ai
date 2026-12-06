"""M06a — forecast a new gateway latency breach in the next two batches.

Targets come from measured latency, not injection schedules. Features only use
current/past telemetry. Models and thresholds are fit on disjoint episodes.
"""
import argparse
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, precision_recall_fscore_support
from sklearn.model_selection import train_test_split

from .live_ml import OWN, GRAPH, GLOBAL, features, global_features, fit_forest

HORIZON=2
CALIBRATION=3
EXTRA=["gateway_margin","gateway_margin_change","gateway_margin_change2"]
INPUTS=GLOBAL+OWN+GRAPH+EXTRA


def design(raw):
    """No future samples, labels or episode identifiers in model input columns."""
    f=features(raw,CALIBRATION)
    ticks=global_features(f)
    g=f.loc[f.service.eq("gateway"),["episode","tick",*OWN,*GRAPH]]
    ticks=ticks.merge(g,on=["episode","tick"],validate="one_to_one")
    measured=raw.loc[raw.service.eq("gateway"),["episode","tick","latency_mean_ms"]].copy()
    if measured.latency_mean_ms.isna().any() or not np.isfinite(measured.latency_mean_ms).all():
        raise ValueError("forecasting requires observed gateway latency in all batches")
    measured=measured.sort_values(["episode","tick"])
    base=measured[measured.tick<CALIBRATION].groupby("episode").latency_mean_ms.median()
    # Experimental relative latency SLO: both 2x baseline and at least +20ms.
    measured["limit"]=np.maximum(2*measured.episode.map(base),measured.episode.map(base)+20.)
    measured["gateway_margin"]=measured.latency_mean_ms/measured.limit
    group=measured.groupby("episode").gateway_margin
    measured["gateway_margin_change"]=group.diff().fillna(0.)
    measured["gateway_margin_change2"]=group.diff(2).fillna(0.)/2
    ticks=ticks.merge(measured[["episode","tick",*EXTRA]],on=["episode","tick"],
                      validate="one_to_one").sort_values(["episode","tick"]).reset_index(drop=True)
    if not np.isfinite(ticks[INPUTS].to_numpy()).all():
        raise ValueError("non-finite forecast features")
    return ticks


def targets(ticks):
    """Label only rows with a fully observed two-batch future; no cross-episode shifts."""
    d=ticks.copy()
    d["breach"]=d.gateway_margin>=1.
    grp=d.groupby("episode").breach
    a,b=grp.shift(-1),grp.shift(-2)
    d["eligible"]=(~d.breach)&a.notna()&b.notna()
    d["target"]=(a.eq(True)|b.eq(True)).astype(int)
    return d


def split(manifest,seed):
    m=pd.DataFrame(manifest).sort_values("episode")
    if m.episode.duplicated().any() or len(m)<48 or set(m.fault)!={"none","ramp","pulse","abrupt"}:
        raise ValueError("collect at least 48 forecast-profile episodes")
    train,rest=train_test_split(m,test_size=.4,random_state=seed,stratify=m.fault)
    val,test=train_test_split(rest,test_size=.5,random_state=seed,stratify=rest.fault)
    return [sorted(x.episode.astype(int).tolist()) for x in (train,val,test)]


def scores(y,pred):
    p,r,f,_=precision_recall_fscore_support(y,pred,average="binary",zero_division=0)
    return {"precision":float(p),"recall":float(r),"f1":float(f)}


def choose(y,predictions,thresholds):
    return float(max(thresholds,key=lambda t:(scores(y,predictions>=t)["f1"],
                                               scores(y,predictions>=t)["precision"],t)))


def report_method(rows,prob,threshold):
    rows=rows.copy()
    rows["warning"]=(np.asarray(prob)>=threshold)&rows.eligible
    eligible=rows[rows.eligible]
    result=scores(eligible.target,eligible.warning)
    result["eligible_batches"]=int(len(eligible))
    result["positive_batches"]=int(eligible.target.sum())
    result["false_warning_batches"]=int((eligible.warning&eligible.target.eq(0)).sum())
    result["warning_batches"]=int(eligible.warning.sum())
    result["average_precision"]=float(average_precision_score(eligible.target,
        np.asarray(prob)[rows.eligible.to_numpy()])) if eligible.target.any() else None
    # Count distinct measured breach onsets, not injection labels. Only onsets
    # with at least one fully observed eligible forecast origin can be scored.
    leads=[]; events=0
    for _,g in rows.groupby("episode"):
        g=g.sort_values("tick")
        onset=g.breach & ~g.breach.shift(1,fill_value=False)
        for t in g.loc[onset,"tick"]:
            prior=g[(g.tick>=t-HORIZON)&(g.tick<t)&g.eligible]
            if prior.empty:
                continue
            events+=1
            warned=prior[prior.warning]
            if not warned.empty:
                leads.append(int(t-warned.tick.min()))
    result.update(breach_onsets_evaluable=events,onsets_warned=len(leads),
                  onset_warning_recall=len(leads)/events if events else None,
                  median_warning_lead_batches=float(np.median(leads)) if leads else None)
    return result


def run(data="artifacts/forecast_data",out="artifacts/forecast_ml",seed=42):
    source=Path(data);out=Path(out);out.mkdir(parents=True,exist_ok=True)
    capture=json.loads((source/"capture.json").read_text())
    if capture.get("profile")!="forecast":
        raise ValueError("requires a forecast-profile capture")
    manifest=json.loads((source/"incidents.json").read_text())
    groups=split(manifest,seed)
    rows=targets(design(pd.read_csv(source/"telemetry.csv")))
    if set(rows.episode)!=set.union(*map(set,groups)):
        raise ValueError("capture and manifest differ")
    train,val,test=[rows[rows.episode.isin(g)].copy() for g in groups]
    tr=train[train.eligible];va=val[val.eligible];te=test[test.eligible]
    if any(x.target.nunique()!=2 for x in (tr,va,te)):
        raise ValueError("need positive and negative eligible batches in all splits")
    model=fit_forest(tr[INPUTS],tr.target,seed)
    # Tune thresholds on validation only, including the simple margin baseline.
    rf=model.predict_proba(va[INPUTS])[:,1]
    threshold=choose(va.target,rf,np.linspace(.05,.95,19))
    margin_threshold=choose(va.target,va.gateway_margin.to_numpy(),np.linspace(.3,.95,14))
    def compare(part):
        # Linear trend projects the current normalized latency two batches ahead.
        linear=(part.gateway_margin+HORIZON*part.gateway_margin_change2).to_numpy()
        return {"persistence":report_method(part,part.gateway_margin.to_numpy(),1.),
                "near_threshold":report_method(part,part.gateway_margin.to_numpy(),margin_threshold),
                "linear_trend":report_method(part,linear,1.),
                "random_forest":report_method(part,model.predict_proba(part[INPUTS])[:,1],threshold)}
    report={"dataset":"measured local HTTP latency interventions",
            "target":"currently below gateway latency limit; measured breach within next 2 batches",
            "limit":"max(2 * median of first 3 batches, baseline + 20 ms)",
            "horizon_batches":HORIZON,"seed":seed,"episodes":dict(zip(("train","validation","test"),map(len,groups))),
            "threshold":threshold,"near_threshold":margin_threshold,
            "validation":compare(val),"test":compare(test),
            "test_scenarios":{k:int(v) for k,v in pd.Series([m["fault"] for m in manifest if m["episode"] in groups[2]]).value_counts().items()},
            "limitations":"Controlled latency interventions, fixed topology, known healthy calibration. Batch horizon is not wall-clock time. Predicts latency threshold crossings, not arbitrary outages or causal propagation."}
    joblib.dump({"model":model,"features":INPUTS,"threshold":threshold,
                 "horizon":HORIZON,"calibration":CALIBRATION},out/"model.joblib")
    (out/"evaluation.json").write_text(json.dumps(report,indent=2)+"\n")
    (out/"splits.json").write_text(json.dumps(dict(zip(("train","validation","test"),groups)),indent=2)+"\n")
    test=test.copy();test["rf_score"]=model.predict_proba(test[INPUTS])[:,1]
    test["rf_warning"]=test.eligible & test.rf_score.ge(threshold)
    test[["episode","tick","gateway_margin","breach","eligible","target","rf_score","rf_warning"]].to_csv(out/"test_predictions.csv",index=False)
    print(json.dumps(report,indent=2))
    return report


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data",default="artifacts/forecast_data")
    p.add_argument("--out",default="artifacts/forecast_ml")
    p.add_argument("--seed",type=int,default=42)
    run(**vars(p.parse_args()))
