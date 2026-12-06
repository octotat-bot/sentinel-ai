"""Send measured live HTTP batches to the local inference API as they arrive."""
import argparse
import time
from pathlib import Path
from datetime import datetime, timezone
from .live import collect
from .replay import request


def run(base="http://127.0.0.1:8000",episodes=3,seed=731,requests=4,delay=.7,
        base_port=18700,out=None):
    if not 3<=episodes<=12 or not 0<=delay<=5:
        raise ValueError("demo requires 3–12 episodes and 0–5 seconds display delay")
    health=request(base,"/health")
    if health["calibration_ticks"]>5:
        raise ValueError("model calibration exceeds demo warm-up")
    if out is None:
        out=Path("artifacts/live_demo")/datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
    sessions={}
    def on_batch(ep,tick,metrics):
        if tick==0:
            sessions[ep]=request(base,"/sessions",{})["session_id"]
            print(f"Live episode {ep}: session={sessions[ep]}",flush=True)
        result=request(base,f"/sessions/{sessions[ep]}/telemetry",
                       {"tick":tick,"services":metrics})
        entry=result["latest"]
        score=entry["detector_score"]
        display="calibrating" if score is None else f"{score:.4f}"
        root=result["incident"]["root_candidate"] if result["incident"] else "-"
        print(f"tick={tick:02d} score={display} root={root}",flush=True)
        if delay:
            time.sleep(delay)
    collect(out=out,episodes=episodes,seed=seed,base_port=base_port,
            requests=requests,on_batch=on_batch)
    print("Completed sessions:",sessions,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base",default="http://127.0.0.1:8000")
    p.add_argument("--episodes",type=int,default=3)
    p.add_argument("--seed",type=int,default=731)
    p.add_argument("--requests",type=int,default=4)
    p.add_argument("--delay",type=float,default=.7)
    p.add_argument("--base-port",type=int,default=18700)
    p.add_argument("--out",default=None)
    run(**vars(p.parse_args()))
