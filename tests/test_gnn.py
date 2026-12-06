import unittest
import numpy as np
import pandas as pd
try:
    import torch
    from sentinel.gnn import RankNet, adjacency, snapshots, fit_network
    HAS_TORCH=True
except ModuleNotFoundError as exc:
    if exc.name!="torch":
        raise
    HAS_TORCH=False
from sentinel.live import SERVICES
from sentinel.live_ml import OWN

@unittest.skipUnless(HAS_TORCH,"Install torch for M04 tests")
class GNNTests(unittest.TestCase):
    def test_directed_adjacency(self):
        d,c=adjacency()
        gateway=SERVICES.index("gateway")
        orders=SERVICES.index("orders")
        db=SERVICES.index("database")
        self.assertEqual(d[gateway,orders].item(),.5)
        self.assertEqual(d[db].sum().item(),0.)
        self.assertGreater(c[orders,gateway].item(),0.)
        self.assertEqual(d[orders,gateway].item(),0.)
    def test_graph_free_control(self):
        torch.manual_seed(7)
        a=RankNet(graph=False)
        x=torch.randn(2,len(SERVICES),len(OWN))
        y=x.clone()
        y[:,1,:]+=10
        torch.testing.assert_close(a(x)[:,0],a(y)[:,0])
        self.assertEqual(a(x).shape,(2,len(SERVICES)))
    def test_graph_neighbor_effect(self):
        model=RankNet(graph=True)
        with torch.no_grad():
            for p in model.parameters():
                p.fill_(.05)
        x=torch.zeros(1,len(SERVICES),len(OWN))
        y=x.clone()
        y[:,SERVICES.index("orders"),:]+=1
        self.assertGreater(model(y)[0,SERVICES.index("gateway")].item(),
                           model(x)[0,SERVICES.index("gateway")].item())
    def test_snapshot_order(self):
        rows=pd.DataFrame([dict(episode=0,tick=3,service=s,active=1,is_root=int(i==2),
                                **{f:float(i) for f in OWN})
                           for i,s in enumerate(SERVICES)])
        x,y,keys=snapshots(rows.iloc[::-1],True)
        np.testing.assert_array_equal(x[0,:,0],np.arange(len(SERVICES)))
        self.assertEqual(y.tolist(),[2])
        self.assertEqual(keys,[(0,3)])
    def test_training_smoke(self):
        torch.manual_seed(42)
        torch.set_num_threads(1)
        x=torch.rand(8,len(SERVICES),len(OWN))
        y=torch.arange(8)%len(SERVICES)
        model,info=fit_network(x,y,x,y,True,7,epochs=2)
        self.assertTrue(np.isfinite(info["validation_loss"]))
        self.assertEqual(model(x).shape,(8,len(SERVICES)))
