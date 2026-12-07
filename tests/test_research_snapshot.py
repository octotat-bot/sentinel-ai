import json
from pathlib import Path
import unittest


class ResearchSnapshotTests(unittest.TestCase):
    def test_dashboard_mirrors_reported_results(self):
        root = Path(__file__).resolve().parents[1]
        bundled = json.loads((root / "frontend/app/research/results.json").read_text())
        for name in ("m04-holdout-results.json", "m06-forecast-results.json", "rcaeval-m02-results.json"):
            with self.subTest(report=name):
                self.assertEqual(bundled[name], json.loads((root / "docs" / name).read_text()))
