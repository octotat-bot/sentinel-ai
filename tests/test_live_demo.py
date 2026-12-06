import unittest
from unittest.mock import patch
from sentinel.live_demo import run
from sentinel.live import SERVICES

class LiveDemoTests(unittest.TestCase):
    @patch("sentinel.live_demo.collect")
    @patch("sentinel.live_demo.request")
    def test_forwards_only_metrics(self, request, collect):
        captured=[]
        def fake_request(base,path,body=None):
            captured.append((path,body))
            if path=="/health": return {"calibration_ticks":3}
            if path=="/sessions": return {"session_id":"s1"}
            return {"latest":{"detector_score":None},"incident":None}
        request.side_effect=fake_request
        metrics=[{"service":s,"request_count":4,"error_count":0,"error_rate":0.,
                  "latency_mean_ms":10.,"latency_p95_ms":12.} for s in SERVICES]
        def fake_collect(**kwargs):
            kwargs["on_batch"](0,0,metrics)
        collect.side_effect=fake_collect
        run(delay=0,out="unused")
        self.assertEqual(captured[-1],("/sessions/s1/telemetry",{"tick":0,"services":metrics}))
