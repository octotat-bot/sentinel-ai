import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from sentinel.hosted_models import INPUTS, load_models


class ReleaseModelsTest(unittest.TestCase):
    def test_recorded_versions_and_bytes_load(self):
        diagnosis, forecast = load_models()
        self.assertIn("graph_ranker", diagnosis)
        self.assertIn("model", forecast)

    def test_reject_incompatible_runtime_or_changed_bytes_before_load(self):
        with TemporaryDirectory() as folder:
            copy = Path(folder)
            shutil.copytree(INPUTS, copy, dirs_exist_ok=True)
            manifest_file = copy/"manifest.json"
            manifest = json.loads(manifest_file.read_text())
            with patch("sentinel.hosted_models.joblib.load") as deserialize:
                (copy/"diagnosis.joblib.gz").write_bytes(b"changed")
                with self.assertRaisesRegex(RuntimeError, "checksum"):
                    load_models(copy)
                manifest["versions"]["scikit-learn"] = "0.1"
                manifest_file.write_text(json.dumps(manifest))
                with self.assertRaisesRegex(RuntimeError, "runtime"):
                    load_models(copy)
                deserialize.assert_not_called()
