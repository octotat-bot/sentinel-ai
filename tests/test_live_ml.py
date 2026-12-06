import unittest
import numpy as np
import pandas as pd
from sentinel.live import SERVICES
from sentinel.live_ml import features, global_features, OWN, GRAPH, GLOBAL, first_alerts, event_metrics, split_manifest

def telemetry(n=8):
    return pd.DataFrame([dict(episode=0,tick=t,service=s,request_count=4,error_count=0,
                              error_rate=0.,latency_mean_ms=10.+t,latency_p95_ms=12.+t)
                         for t in range(n) for s in SERVICES])

class LiveMLTests(unittest.TestCase):
    def test_causal_features(self):
        raw=telemetry()
        a=features(raw)
        b=features(raw[raw.tick<=5])
        np.testing.assert_allclose(a.loc[a.tick<=5,OWN+GRAPH],b[OWN+GRAPH])
        self.assertEqual(set(global_features(b).columns),{"episode","tick",*GLOBAL})
    def test_missing_traffic(self):
        raw=telemetry()
        mask=(raw.tick==5)&(raw.service=="cache")
        raw.loc[mask,["request_count","error_rate","latency_mean_ms","latency_p95_ms"]]=[0,np.nan,np.nan,np.nan]
        f=features(raw)
        row=f[(f.tick==5)&(f.service=="cache")].iloc[0]
        self.assertEqual(row.no_traffic,1)
        self.assertEqual(row.latency_missing,1)
        self.assertTrue(np.isfinite(f[OWN+GRAPH].to_numpy()).all())
    def test_first_alert_not_oracle(self):
        ticks=pd.DataFrame({"episode":[0]*5+[1]*5,"tick":list(range(3,8))*2,
                            "score":[.9,.9,.1,.9,.9,.1,.1,.9,.9,.1]})
        manifest=[dict(episode=0,root="cache",onset_tick=5,recovery_tick=8),
                  dict(episode=1,root=None,onset_tick=None,recovery_tick=None)]
        self.assertEqual(first_alerts(ticks,.5,2),{0:4,1:6})
        metrics,_=event_metrics(ticks,manifest,.5,2)
        self.assertEqual(metrics["early_alert"],1)
        self.assertEqual(metrics["healthy_alert"],1)
        self.assertEqual(metrics["detected"],0)
    def test_split(self):
        manifest=[dict(episode=i,fault=("none","delay","error")[i%3]) for i in range(90)]
        a,b,c=map(set,split_manifest(manifest,42))
        self.assertEqual(len(a|b|c),90)
        self.assertFalse(a&b or a&c or b&c)
        self.assertEqual([len(a),len(b),len(c)],[54,18,18])
