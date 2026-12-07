import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

try:
    from fastapi.testclient import TestClient
    from sentinel.public import INPUTS, create_public_app, infer_recordings
    HAS_API = True
except ModuleNotFoundError as exc:
    if exc.name not in ("fastapi", "pydantic", "httpx"):
        raise
    HAS_API = False


@unittest.skipUnless(HAS_API, "Install the API lock for portfolio tests")
class PublicPortfolioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_public_app("api.example.org", "https://portfolio.example.org")
        cls.client = TestClient(cls.app, base_url="https://api.example.org")
        cls.client.__enter__()
        cls.addClassCleanup(cls.client.__exit__, None, None, None)

    def test_public_read_surface(self):
        self.assertEqual({route.path for route in self.app.routes},
                         {"/health", "/scenarios", "/scenarios/{key}"})
        self.assertTrue(all(route.methods == {"GET"} for route in self.app.routes))
        self.assertEqual(self.client.get("/health").json()["mode"], "recorded-replay")
        self.assertEqual(self.client.get("/scenarios/missing").status_code, 404)

    def test_hosts_and_cors(self):
        response = self.client.get("/scenarios", headers={"Origin": "https://portfolio.example.org"})
        self.assertEqual(response.headers["access-control-allow-origin"], "https://portfolio.example.org")
        self.assertNotIn("access-control-allow-origin", self.client.get("/scenarios",
                         headers={"Origin":"https://other.example.org"}).headers)
        self.assertEqual(self.client.get("/health", headers={"Host":"other.example.org"}).status_code, 400)
        for host, origin in [("*", "https://portfolio.example.org"), ("api.example.org", "*"),
                             ("api.example.org", "http://portfolio.example.org")]:
            with self.assertRaises(ValueError):
                create_public_app(host, origin)

    def test_recorded_batches_and_inference(self):
        inputs = json.loads((INPUTS / "recordings.json").read_text())
        catalog = self.client.get("/scenarios").json()
        self.assertEqual(len(catalog), 4)
        for info, source in zip(catalog, inputs, strict=True):
            with self.subTest(scenario=info["id"]):
                replay = self.client.get("/scenarios/" + info["id"]).json()
                self.assertEqual(info, replay["scenario"])
                self.assertEqual(len(replay["forecasts"]), info["batch_count"])
                for entry, batch, forecast in zip(replay["timeline"], source["batches"], replay["forecasts"], strict=True):
                    self.assertEqual(entry["services"], batch["services"])
                    self.assertEqual(entry["tick"], forecast["tick"])
                    if entry["tick"] >= replay["calibration_ticks"]:
                        self.assertEqual(len(entry["ranking"]), 6)
                        self.assertLessEqual(0, entry["detector_score"])
                        self.assertLessEqual(entry["detector_score"], 1)
        cache = self.client.get("/scenarios/cache-delay").json()
        self.assertEqual(cache["incident"]["root_candidate"], "cache")
        self.assertEqual(cache["incident"]["first_alert_tick"], 7)
        self.assertTrue(any(f["score"] is not None for f in self.client.get("/scenarios/gateway-ramp").json()["forecasts"]))

    def test_reject_before_deserializing_untrusted_bytes_or_versions(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            shutil.copy(INPUTS / "manifest.json", root)
            (root / "diagnosis.joblib.gz").write_bytes(b"invalid")
            with patch("sentinel.public.joblib.load") as loader:
                with self.assertRaisesRegex(RuntimeError, "checksum"):
                    infer_recordings(root)
                manifest = json.loads((root / "manifest.json").read_text())
                manifest["versions"]["scikit-learn"] = "0.0"
                (root / "manifest.json").write_text(json.dumps(manifest))
                with self.assertRaisesRegex(RuntimeError, "requires scikit-learn"):
                    infer_recordings(root)
                loader.assert_not_called()
