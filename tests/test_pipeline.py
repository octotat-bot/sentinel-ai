import unittest
import numpy as np
from sentinel.simulate import generate, upstream_distances
from sentinel.features import extract, FEATURES
from sentinel.pipeline import split_episodes

class PipelineTests(unittest.TestCase):
    def test_reproducible(self):
        self.assertTrue(generate(3,5).equals(generate(3,5)))
    def test_graph(self):
        self.assertEqual(upstream_distances('database')['gateway'],2)
        self.assertNotIn('auth',upstream_distances('database'))
    def test_disjoint(self):
        a,b,c=map(set,split_episodes(range(100)))
        self.assertFalse(a&b or a&c or b&c)
        self.assertEqual(len(a|b|c),100)
    def test_features_causal(self):
        raw=generate(2,3)
        a=extract(raw); b=extract(raw[raw.time<=30])
        a=a[a.time<=30].reset_index(drop=True)
        np.testing.assert_allclose(a[FEATURES],b[FEATURES])
    def test_ground_truth(self):
        raw=generate(10,3)
        self.assertTrue((raw.loc[raw.is_root==1,'service']==raw.loc[raw.is_root==1,'root']).all())
        self.assertTrue((raw.loc[raw.affected==1,'time']>=raw.loc[raw.affected==1,'onset']).all())

if __name__=='__main__': unittest.main()
