import random
import unittest
import numpy as np
import pandas as pd
from sentinel.live import SERVICES, State, forecast_schedule
from sentinel.forecast import design, targets, INPUTS, report_method

def samples(n=12):
    return pd.DataFrame([dict(episode=0,tick=t,service=s,request_count=4,error_count=0,
        error_rate=0.,latency_mean_ms=30.+max(t-5,0)*10 if s=="gateway" else 5.,
        latency_p95_ms=35.+max(t-5,0)*10 if s=="gateway" else 6.)
        for t in range(n) for s in SERVICES])

class ForecastTests(unittest.TestCase):
    def test_causal_design(self):
        raw=samples()
        a=design(raw)
        b=design(raw[raw.tick<=8])
        np.testing.assert_allclose(a.loc[a.tick<=8,INPUTS],b[INPUTS])
    def test_targets_and_episode_boundary(self):
        ticks=pd.DataFrame({"episode":[0]*5+[1]*5,"tick":list(range(5))*2,
                            "gateway_margin":[.3,.5,.7,1.1,1.2,.1,.2,.3,.4,.5]})
        t=targets(ticks)
        self.assertEqual(t.loc[t.eligible,"target"].tolist(),[0,1,1,0,0,0])
        self.assertFalse(t.loc[t.tick>=3,"eligible"].any())
        result=report_method(t,np.array([0,1,1,0,0,0,0,0,0,0]),.5)
        self.assertEqual(result["onsets_warned"],1)
        self.assertEqual(result["median_warning_lead_batches"],2.)
    def test_schedule_and_fault_bounds(self):
        for kind in ("none","ramp","pulse","abrupt"):
            s=forecast_schedule(kind,random.Random(42),5,12,3)
            self.assertEqual(len(s),20)
            self.assertTrue(all(v==0 for v in s[:5]+s[-3:]))
            self.assertTrue(all(0<=v<=180 for v in s))
            self.assertEqual(any(s),kind!="none")
        state=State()
        state.set_fault("delay",30)
        self.assertEqual(state.delay_ms,30)
        with self.assertRaises(ValueError): state.set_fault("delay",float("nan"))
        with self.assertRaises(ValueError): state.set_fault("delay",181)
