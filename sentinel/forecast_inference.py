"""Opt-in forecast inference, deliberately separate from incident detection."""
import math
import joblib
import pandas as pd
from .forecast import INPUTS, CALIBRATION, HORIZON, design


def validate_forecast(bundle):
    model=bundle["model"]
    if (list(bundle["features"])!=INPUTS or list(model.feature_names_in_)!=INPUTS
        or list(model.classes_)!=[0,1] or bundle["calibration"]!=CALIBRATION
        or bundle["horizon"]!=HORIZON or not 0<=float(bundle["threshold"])<=1):
        raise ValueError("incompatible forecast artifact")
    return bundle


def load_forecast(path):
    # Only use the locally trained, trusted artifact.
    return validate_forecast(joblib.load(path))


def predict_forecast(rows,bundle):
    """Score observed history only. Never reads future labels or creates alerts."""
    if bundle is None:
        return {"status":"disabled","score":None,"horizon_batches":HORIZON}
    tick=max((r["tick"] for r in rows),default=-1)
    result={"tick":tick,"score":None,"horizon_batches":HORIZON,
            "threshold":float(bundle["threshold"])}
    if tick<CALIBRATION:
        return {**result,"status":"calibrating"}
    raw=pd.DataFrame(rows)
    gw=raw[raw.service.eq("gateway")]
    if gw.latency_mean_ms.isna().any():
        return {**result,"status":"unavailable","reason":"Gateway latency missing in history."}
    baseline=float(gw.loc[gw.tick<CALIBRATION,"latency_mean_ms"].median())
    limit=max(2*baseline,baseline+20.)
    current=float(gw.loc[gw.tick==tick,"latency_mean_ms"].iloc[0])
    result.update(latency_ms=current,limit_ms=limit)
    if current>=limit:
        return {**result,"status":"already_above_limit"}
    row=design(raw).loc[lambda x:x.tick==tick,INPUTS]
    score=float(bundle["model"].predict_proba(row)[0,1])
    if not math.isfinite(score) or not 0<=score<=1:
        raise ValueError("invalid forecast output")
    return {**result,"status":"experimental_signal" if score>=result["threshold"] else "below_threshold",
            "score":score}
