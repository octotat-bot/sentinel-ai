import unittest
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
