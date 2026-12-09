from contextlib import closing
import unittest
from unittest.mock import patch
import json
import sqlite3
from tempfile import TemporaryDirectory
from pathlib import Path
import numpy as np
try:
    from fastapi.testclient import TestClient
    from sentinel.api import create_app
    HAS_API=True
except ModuleNotFoundError as exc:
    if exc.name not in ("fastapi","pydantic","httpx"):
        raise
    HAS_API=False
from sentinel.live import SERVICES
from sentinel.live_ml import OWN, GRAPH, GLOBAL


class StubModel:
    classes_=[0,1]
    def __init__(self,columns,rank=False):
        self.feature_names_in_=columns
        self.rank=rank
    def predict_proba(self,frame):
        if self.rank:
            p=np.where(frame.error_delta.to_numpy()>0,.95,.05)
        else:
            p=np.where(frame.error_delta_max.to_numpy()>0,.95,.05)
        return np.column_stack([1-p,p])


def bundle():
    return dict(own_features=OWN,graph_features=GRAPH,global_features=GLOBAL,
                detector=StubModel(GLOBAL),graph_ranker=StubModel(OWN+GRAPH,True),
                threshold=.9,persistence=2,calibration=3)


def batch(tick,fault=False):
    return {"tick":tick,"services":[dict(service=s,request_count=4,
            error_count=4 if fault and s=="cache" else 0,
            error_rate=1. if fault and s=="cache" else 0.,
            latency_mean_ms=10.,latency_p95_ms=12.) for s in SERVICES]}


@unittest.skipUnless(HAS_API,"Install requirements-api.txt for API tests")
class APITests(unittest.TestCase):
    def test_stream_and_first_alert(self):
        with TestClient(create_app(bundle())) as c:
            self.assertEqual(c.get("/health").status_code,200)
            sid=c.post("/sessions").json()["session_id"]
            endpoint=f"/sessions/{sid}/telemetry"
            for t in range(3):
                res=c.post(endpoint,json=batch(t))
                self.assertEqual(res.status_code,200,res.text)
                self.assertEqual(res.json()["latest"]["status"],"calibrating")
            self.assertIsNone(c.post(endpoint,json=batch(3,True)).json()["incident"])
            incident=c.post(endpoint,json=batch(4,True)).json()["incident"]
            self.assertEqual(incident["first_alert_tick"],4)
            self.assertEqual(incident["root_candidate"],"cache")
            self.assertEqual(c.post(endpoint,json=batch(5)).json()["incident"],incident)
            self.assertEqual(c.get(f"/sessions/{sid}").json()["next_tick"],6)
            self.assertEqual(c.delete(f"/sessions/{sid}").status_code,200)
            self.assertEqual(c.get(f"/sessions/{sid}").status_code,404)
    def test_invalid_input_does_not_advance(self):
        with TestClient(create_app(bundle())) as c:
            sid=c.post("/sessions").json()["session_id"]
            endpoint=f"/sessions/{sid}/telemetry"
            self.assertEqual(c.post(endpoint,json=batch(1)).status_code,409)
            b=batch(0);b["root"]="cache"
            self.assertEqual(c.post(endpoint,json=b).status_code,422)
            b=batch(0);b["services"][0]["error_count"]=5
            self.assertEqual(c.post(endpoint,json=b).status_code,422)
            self.assertEqual(c.post(endpoint,json=batch(0,True)).status_code,422)
            self.assertEqual(c.get(f"/sessions/{sid}").json()["next_tick"],0)
            self.assertEqual(c.post(endpoint,json=batch(0)).status_code,200)

    def test_history_survives_restart_and_delete(self):
        with TemporaryDirectory() as folder:
            path=Path(folder)/"history.sqlite3"
            with TestClient(create_app(bundle(),lab_enabled=False,storage_path=path)) as c:
                self.assertTrue(c.get("/health").json()["history_persistent"])
                sid=c.post("/sessions").json()["session_id"]
                endpoint=f"/sessions/{sid}/telemetry"
                for t in range(5):
                    self.assertEqual(c.post(endpoint,json=batch(t,t>=3)).status_code,200)
                before=c.get(f"/sessions/{sid}").json()
                self.assertEqual(before["incident"]["root_candidate"],"cache")
            changed=bundle()
            changed["threshold"]=.75
            with TestClient(create_app(changed,lab_enabled=False,storage_path=path)) as c:
                after=c.get(f"/sessions/{sid}").json()
                self.assertTrue(after["archived"])
                self.assertEqual(after["timeline"],before["timeline"])
                self.assertEqual(after["incident"],before["incident"])
                self.assertEqual(after["threshold"],before["threshold"])
                self.assertTrue(c.get("/sessions").json()["sessions"][0]["archived"])
                self.assertEqual(c.post(endpoint,json=batch(5)).status_code,409)
                self.assertEqual(c.get(f"/sessions/{sid}/forecast").json()["status"],"unavailable")
                self.assertEqual(c.delete(f"/sessions/{sid}").status_code,200)
            with TestClient(create_app(bundle(),lab_enabled=False,storage_path=path)) as c:
                self.assertEqual(c.get(f"/sessions/{sid}").status_code,404)

    def test_local_host_and_origin_guards(self):
        with TestClient(create_app(bundle(),lab_enabled=False)) as c:
            self.assertEqual(c.get("/health",headers={"Host":"untrusted.example"}).status_code,400)
            self.assertEqual(c.post("/sessions",headers={"Origin":"https://untrusted.example"}).status_code,403)
            self.assertEqual(c.get("/sessions").json()["sessions"],[])
            self.assertEqual(c.post("/sessions",headers={"Origin":"http://localhost:3000"}).status_code,201)
            self.assertEqual(c.post("/sessions",headers={"Origin":"http://127.0.0.1:8000"}).status_code,201)

    def test_review_legacy_archive_and_conflict(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "history.sqlite3"
            with TestClient(create_app(bundle(), storage_path=path)) as c:
                sid = c.post("/sessions").json()["session_id"]
                session = f"/sessions/{sid}"
                update = {"revision": 0, "status": "investigating", "note": "Check cache latency"}
                self.assertEqual(c.put(session + "/review", json=update).status_code, 409)
                for tick in range(5):
                    c.post(session + "/telemetry", json=batch(tick, tick >= 3)).raise_for_status()
                evidence = c.get(session).json()["incident"]
            # Reproduce the original on-disk snapshot format.
            with closing(sqlite3.connect(path)) as db, db:
                payload = json.loads(db.execute("SELECT payload FROM sessions").fetchone()[0])
                del payload["review"], payload["experiment"]
                db.execute("UPDATE sessions SET payload=?", (json.dumps(payload),))
            app = create_app(bundle(), storage_path=path)
            with TestClient(app) as c:
                endpoint = session + "/review"
                self.assertEqual(c.put(endpoint, json=update, headers={"Origin":"https://example.org"}).status_code, 403)
                self.assertEqual(c.put(endpoint, json={**update, "note": "x"*2001}).status_code, 422)
                with patch.object(app.state.engine.store, "save", side_effect=sqlite3.OperationalError):
                    with self.assertRaises(sqlite3.OperationalError):
                        c.put(endpoint, json=update)
                saved = c.put(endpoint, json=update).json()
                self.assertEqual(saved["revision"], 1)
                self.assertEqual(c.put(endpoint, json=update).status_code, 409)
            with TestClient(create_app(bundle(), storage_path=path)) as c:
                restored = c.get(session).json()
                self.assertTrue(restored["archived"])
                self.assertEqual(restored["review"], saved)
                self.assertEqual(restored["incident"], evidence)
                self.assertEqual(c.get("/sessions").json()["sessions"][0]["review_status"], "investigating")

    def test_interrupted_lab_is_archived(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "history.sqlite3"
            app = create_app(bundle(), storage_path=path)
            with TestClient(app) as c:
                sid = app.state.engine.create({"status":"running","fault":"delay"})["session_id"]
                self.assertEqual(c.delete(f"/sessions/{sid}").status_code, 409)
            with TestClient(create_app(bundle(), storage_path=path)) as c:
                experiment = c.get(f"/sessions/{sid}").json()["experiment"]
                self.assertEqual(experiment, {"status":"interrupted","fault":"delay"})

    def test_only_loopback_peers_can_write(self):
        with TestClient(create_app(bundle()), client=("192.0.2.1", 40000)) as c:
            self.assertEqual(c.post("/sessions").status_code, 403)
            self.assertEqual(c.get("/sessions").json()["sessions"], [])
