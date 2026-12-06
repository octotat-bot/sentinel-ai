import unittest
import numpy as np
import pandas as pd
from sentinel.benchmark import summarize_case, evaluate, FEATURES

class BenchmarkTests(unittest.TestCase):
    def test_rank_and_feature_isolation(self):
        t=np.arange(400)
        a=np.sin(t)
        b=np.sin(t)+30*(t>=300)
        frame=pd.DataFrame({"time":t,"a_cpu":a,"b_cpu":b})
        data=summarize_case(frame,300,"b","case1",1,"cpu")
        self.assertEqual(len(data),2)
        self.assertEqual(data.is_root.sum(),1)
        self.assertEqual(evaluate(data,data.shift_max)["top1"],1.0)
        other=summarize_case(frame,300,"a","case2",2,"memory")
        np.testing.assert_allclose(data[FEATURES],other[FEATURES])
        after=frame.copy()
        after.loc[after.time>360,"a_cpu"]=10000
        np.testing.assert_allclose(data[FEATURES],summarize_case(after,300,"b","case1",1,"cpu")[FEATURES])
    def test_invalid_onset(self):
        with self.assertRaises(ValueError):
            summarize_case(pd.DataFrame({"time":np.arange(20),"a_cpu":1}),-1,"a","x",1,"cpu")
