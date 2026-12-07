import unittest
from threading import Event
from sentinel.lab import Lab, LabBusy
from sentinel.live import SERVICES, collect

class LabTests(unittest.TestCase):
    def test_single_run_and_label_separation(self):
        entered=Event()
        release=Event()
        seen=[]
        metrics=[dict(service=s,request_count=4,error_count=0,error_rate=0.,
                      latency_mean_ms=10.,latency_p95_ms=12.) for s in SERVICES]
        def fake_collect(**kwargs):
            self.assertEqual(kwargs["scenario"],("cache","delay"))
            self.assertEqual(kwargs["episodes"],1)
            self.assertEqual(kwargs["base_port"],18700)
            entered.set()
            if not release.wait(5):
                raise RuntimeError("test timed out")
            kwargs["on_batch"](0,0,metrics)
        outcomes=[]
        lab=Lab(lambda experiment:{"session_id":"test"},
                lambda sid,batch:seen.append((sid,batch)),
                lambda sid:{"incident":{"root_candidate":"cache","first_alert_tick":7}},
                lambda sid, result: outcomes.append(result),collector=fake_collect,delay=0)
        try:
            self.assertEqual(lab.start("cache","delay")["status"],"running")
            self.assertTrue(entered.wait(5))
            with self.assertRaises(LabBusy):
                lab.start("gateway","error")
            release.set()
            lab.pool.shutdown(wait=True)
            self.assertEqual(seen,[("test",{"tick":0,"services":metrics})])
            self.assertEqual(lab.status()["outcome"],"correct root")
            self.assertEqual(outcomes[0]["outcome"],"correct root")
        finally:
            release.set()
            lab.close()

    def test_invalid_scenario(self):
        with self.assertRaises(ValueError):
            collect(episodes=1,scenario=("external-host","delay"))
        with self.assertRaises(ValueError):
            collect(episodes=1,scenario=("cache","none"))
        with self.assertRaises(ValueError):
            collect(episodes=3,scenario=("cache","delay"))
