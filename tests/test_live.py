import unittest
from sentinel.live import State, DEPENDENCIES, SERVICES

class LiveTests(unittest.TestCase):
    def test_measured_metrics_and_reset(self):
        state=State()
        state.record(200,10)
        state.record(503,30)
        m=state.snapshot()
        self.assertEqual(m["request_count"],2)
        self.assertEqual(m["error_count"],1)
        self.assertEqual(m["error_rate"],.5)
        self.assertEqual(m["latency_mean_ms"],20)
        self.assertEqual(m["latency_p95_ms"],30)
        empty=state.snapshot()
        self.assertEqual(empty["request_count"],0)
        self.assertIsNone(empty["latency_mean_ms"])
    def test_fault_validation(self):
        state=State()
        state.set_fault("delay")
        self.assertEqual(state.fault,"delay")
        with self.assertRaises(ValueError):
            state.set_fault("invalid")
    def test_graph(self):
        self.assertEqual(set(DEPENDENCIES),set(SERVICES))
        self.assertIn("database",DEPENDENCIES["payments"])
        self.assertIn("cache",DEPENDENCIES["auth"])
