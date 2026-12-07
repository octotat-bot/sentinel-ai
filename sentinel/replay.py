"""Stream recorded, unlabeled telemetry batches into the running local API."""
import argparse
import json
import time
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError
import pandas as pd
from .live import METRIC_FIELDS


def request(base,path,body=None):
    req=Request(base.rstrip("/")+path,data=None if body is None else json.dumps(body,allow_nan=False).encode(),
                headers={"Content-Type":"application/json"})
    try:
        with urlopen(req,timeout=30) as res:
            return json.loads(res.read())
    except HTTPError as e:
        raise RuntimeError(f"API {e.code}: {e.read().decode()}") from e


def batches(data,episode):
    """Yield complete measured batches, never fault labels."""
    raw=pd.read_csv(Path(data)/"telemetry.csv")
    ep=raw[raw.episode==episode]
    if ep.empty:
        raise ValueError("episode not found")
    for tick,rows in ep.groupby("tick",sort=True):
        metrics=[]
        for row in rows.itertuples():
            m={"service":row.service}
            for name in METRIC_FIELDS:
                val=getattr(row,name)
                m[name]=None if pd.isna(val) else int(val) if name.endswith("_count") else float(val)
            metrics.append(m)
        yield {"tick":int(tick),"services":metrics}


def replay(data,episode,delay,base):
    source=iter(batches(data,episode))
    first=next(source)
    from itertools import chain
    session=request(base,"/sessions",{})
    sid=session["session_id"]
    print(f"session={sid}",flush=True)
    for payload in chain([first],source):
        tick=payload["tick"]
        result=request(base,f"/sessions/{sid}/telemetry",payload)
        print(json.dumps({"tick":int(tick),"status":result["latest"]["status"],
                          "detector_score":result["latest"]["detector_score"],
                          "root_candidate":result["incident"]["root_candidate"] if result["incident"] else None}),flush=True)
        if delay:
            time.sleep(delay)
    final=request(base,f"/sessions/{sid}")
    print(json.dumps({"session_id":sid,"batches":final["next_tick"],"incident":final["incident"]},indent=2))
    return final


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data",default="artifacts/live_holdout")
    p.add_argument("--episode",type=int,default=1)
    p.add_argument("--delay",type=float,default=.3)
    p.add_argument("--base",default="http://127.0.0.1:8000")
    a=p.parse_args()
    if a.delay<0:
        p.error("delay must be non-negative")
    replay(**vars(a))
