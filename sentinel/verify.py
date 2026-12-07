"""Verify real-model inference and restart persistence in an isolated temporary DB."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from fastapi.testclient import TestClient

from .api import create_app, load_bundle
from .replay import batches


def checked(response, expected=200):
    if response.status_code!=expected:
        raise RuntimeError(f"Expected HTTP {expected}, received {response.status_code}: {response.text}")
    return response.json()


def verify(model="artifacts/live_ml/models.joblib", data="artifacts/live_holdout", episode=1):
    bundle=load_bundle(Path(model))
    samples=list(batches(data,episode))
    with TemporaryDirectory(prefix="sentinel-verify-") as directory:
        path=Path(directory)/"history.sqlite3"
        # Stub-free model inference; no writes to the user's real incident history.
        with TestClient(create_app(bundle=bundle,lab_enabled=False,storage_path=path)) as client:
            sid=checked(client.post("/sessions"),201)["session_id"]
            for batch in samples:
                checked(client.post(f"/sessions/{sid}/telemetry",json=batch))
            before=checked(client.get(f"/sessions/{sid}"))
        with TestClient(create_app(bundle=bundle,lab_enabled=False,storage_path=path)) as client:
            after=checked(client.get(f"/sessions/{sid}"))
            for key in ("timeline","incident","threshold","persistence","calibration_ticks","created_at"):
                if after[key]!=before[key]:
                    raise RuntimeError("Restored session changed: "+key)
            if not after["archived"] or after["next_tick"]!=len(samples):
                raise RuntimeError("Session not restored as a read-only archive")
            checked(client.post(f"/sessions/{sid}/telemetry",
                     json={**samples[-1],"tick":len(samples)}),409)
            checked(client.delete(f"/sessions/{sid}"))
        with TestClient(create_app(bundle=bundle,lab_enabled=False,storage_path=path)) as client:
            checked(client.get(f"/sessions/{sid}"),404)
    incident=before["incident"]
    result={"status":"passed","episode":episode,"batches":len(samples),
            "restored_exactly":True,"archive_write_blocked":True,
            "deletion_persisted":True,"incident_detected":incident is not None,
            "root_candidate":incident["root_candidate"] if incident else None,
            "first_alert_tick":incident["first_alert_tick"] if incident else None,
            "scope":"Integration verification on recorded telemetry; not an independent benchmark."}
    print(json.dumps(result,indent=2))
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model",default="artifacts/live_ml/models.joblib")
    p.add_argument("--data",default="artifacts/live_holdout")
    p.add_argument("--episode",type=int,default=1)
    verify(**vars(p.parse_args()))
