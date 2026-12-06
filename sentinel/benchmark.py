"""M02a: download and evaluate RCAEval RE1-OB measured telemetry.

Uses known injection timestamps for retrospective RCA, not online detection.
Requires: pip install huggingface_hub pyarrow
Run: python -m sentinel.benchmark
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier

REPO = "phamquiluan/RCAEval"
FEATURES = ["shift_max", "shift_mean", "shift_median", "shift_top3",
            "fraction_abnormal", "trend_max", "volatility_max"]


def summarize_case(frame, onset, root, case, repetition, fault):
    """One candidate per service; no labels, identity or file names in features."""
    if "time" not in frame or frame.columns.duplicated().any():
        raise ValueError("missing time or duplicate columns")
    frame = frame.sort_values("time").drop_duplicates("time")
    times = pd.to_numeric(frame["time"], errors="coerce")
    pre = frame.loc[(times >= onset-300) & (times < onset)]
    post = frame.loc[(times >= onset) & (times <= onset+60)]
    if len(pre) < 10 or len(post) < 5:
        raise ValueError("inadequate samples around injection; check timestamp")
    services = {}
    for col in frame.columns:
        if col == "time" or "_" not in col:
            continue
        service, _ = col.split("_", 1)
        a = pd.to_numeric(pre[col], errors="coerce").dropna().to_numpy(float)
        b = pd.to_numeric(post[col], errors="coerce").dropna().to_numpy(float)
        a, b = a[np.isfinite(a)], b[np.isfinite(b)]
        if len(a) < 5 or len(b) < 5:
            continue
        center = np.median(a)
        mad = np.median(np.abs(a-center))
        # Stabilize nearly constant and zero-valued channels; cap extreme ratios.
        scale = max(1.4826*mad, .1*np.std(a), .001*abs(center), 1e-9)
        shift = min(100., abs(np.median(b)-center)/scale)
        mid = len(b)//2
        trend = min(100., abs(np.median(b[mid:])-np.median(b[:mid]))/scale)
        vol = min(100., np.std(b)/scale)
        services.setdefault(service, []).append((shift, trend, vol))
    if root not in services or len(services) < 2:
        raise ValueError("root service unavailable or insufficient candidates")
    rows = []
    for service, values in sorted(services.items()):
        x = np.array(values)
        s = x[:,0]
        rows.append(dict(case=case, repetition=int(repetition), fault=fault,
                         service=service, is_root=int(service==root),
                         shift_max=float(s.max()), shift_mean=float(s.mean()),
                         shift_median=float(np.median(s)),
                         shift_top3=float(np.sort(s)[-3:].mean()),
                         fraction_abnormal=float((s>3).mean()),
                         trend_max=float(x[:,1].max()), volatility_max=float(x[:,2].max())))
    return pd.DataFrame(rows)


def evaluate(frame, scores):
    data = frame.copy()
    data["score"] = scores
    ranks = []
    details = []
    for case, rows in data.groupby("case"):
        rows = rows.sort_values(["score","service"], ascending=[False,True])
        rank = int(np.flatnonzero(rows.is_root.to_numpy())[0])+1
        ranks.append(rank)
        details.append({"case":case,"rank":rank,"prediction":str(rows.service.iloc[0])})
    if not ranks:
        raise ValueError("empty evaluation set")
    return {"cases":len(ranks),"top1":float(np.mean(np.array(ranks)==1)),
            "top3":float(np.mean(np.array(ranks)<=3)),
            "mrr":float(np.mean(1/np.array(ranks))),"details":details}


def run(out="artifacts/rcaeval", cache="data/rcaeval", revision=None):
    from huggingface_hub import HfApi, hf_hub_download
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    revision = HfApi().dataset_info(REPO, revision=revision).sha
    def fetch(name):
        return hf_hub_download(REPO, name, repo_type="dataset",
                               revision=revision, local_dir=cache)
    index = pd.read_parquet(fetch("cases.parquet"))
    selected = index[index.dataset == "RE1-OB"].sort_values("case")
    if len(selected) != 125:
        raise ValueError(f"Expected 125 RE1-OB cases, found {len(selected)}")
    frames, skipped = [], []
    for i, row in enumerate(selected.itertuples(index=False), 1):
        print(f"[{i}/{len(selected)}] Reading {row.case}", flush=True)
        frame = pd.read_parquet(fetch(f"{row.case}/metrics.parquet"))
        try:
            frames.append(summarize_case(frame, int(row.inject_time),
                                         row.root_cause_service, row.case,
                                         row.repetition, row.fault))
        except ValueError as e:
            skipped.append({"case":row.case,"reason":str(e)})
    data = pd.concat(frames, ignore_index=True)
    # Repetitions 1-3 train, 4 validation, 5 test. Entire incidents disjoint.
    # Fault families/services overlap: this is not unseen-fault generalization.
    train = data[data.repetition.isin([1,2,3])]
    val = data[data.repetition==4]
    test = data[data.repetition==5]
    if any(x.empty or x.is_root.nunique()!=2 for x in (train,val,test)):
        raise ValueError("insufficient split coverage")
    model = RandomForestClassifier(n_estimators=200,max_depth=8,min_samples_leaf=3,
                                   class_weight="balanced",random_state=42,n_jobs=1)
    model.fit(train[FEATURES],train.is_root)
    report = {"source":REPO,"revision":revision,"dataset":"RE1-OB",
              "protocol":"known onset, 300 s before and 60 s after; retrospective ranking",
              "split":"repetitions 1-3 train, 4 validation, 5 test",
              "train_cases":int(train.case.nunique()),"skipped":skipped,
              "validation":evaluate(val,model.predict_proba(val[FEATURES])[:,1]),
              "test_model":evaluate(test,model.predict_proba(test[FEATURES])[:,1]),
              "test_baseline":evaluate(test,test.shift_max)}
    data.to_csv(out/"candidate_features.csv",index=False)
    (out/"evaluation.json").write_text(json.dumps(report,indent=2)+"\n")
    import joblib
    joblib.dump({"model":model,"features":FEATURES,"revision":revision},out/"ranker.joblib")
    summary = {k:({a:b for a,b in v.items() if a!="details"} if isinstance(v,dict) else v)
               for k,v in report.items()}
    print(json.dumps(summary,indent=2))
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",default="artifacts/rcaeval")
    p.add_argument("--cache",default="data/rcaeval")
    p.add_argument("--revision",default=None)
    a=p.parse_args()
    run(a.out,a.cache,a.revision)
