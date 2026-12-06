import unittest
import numpy as np
from sentinel.live import SERVICES
from sentinel.forecast import INPUTS
from sentinel.forecast_inference import predict_forecast, validate_forecast

class StubForecast:
    feature_names_in_=INPUTS
    classes_=[0,1]
    def predict_proba(self,frame):
        assert list(frame.columns)==INPUTS
        return np.array([[.2,.8]])

def rows(n=4,last_latency=10.):
    return [dict(episode=0,tick=t,service=s,request_count=4,error_count=0,
        error_rate=0.,latency_mean_ms=last_latency if s=="gateway" and t==n-1 else 10.,
        latency_p95_ms=last_latency if s=="gateway" and t==n-1 else 10.)
        for t in range(n) for s in SERVICES]

class ForecastInferenceTests(unittest.TestCase):
    def setUp(self):
        self.bundle=validate_forecast(dict(model=StubForecast(),features=INPUTS,
                                      threshold=.55,calibration=3,horizon=2))
    def test_disabled_and_calibration(self):
        self.assertEqual(predict_forecast([],None)["status"],"disabled")
        self.assertEqual(predict_forecast(rows(3),self.bundle)["status"],"calibrating")
    def test_scored_and_breach(self):
        x=predict_forecast(rows(),self.bundle)
        self.assertEqual(x["status"],"experimental_signal")
        self.assertEqual(x["limit_ms"],30.)
        self.assertEqual(x["score"],.8)
        self.assertEqual(predict_forecast(rows(last_latency=35),self.bundle)["status"],"already_above_limit")
    def test_missing(self):
        x=rows()
        x[-6]["latency_mean_ms"]=None
        self.assertEqual(predict_forecast(x,self.bundle)["status"],"unavailable")
