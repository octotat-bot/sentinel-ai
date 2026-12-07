"""Package the trusted local research inputs. Run from the root with python -m portfolio.package."""
import gzip
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import sys
import warnings

from sklearn.exceptions import InconsistentVersionWarning
from sentinel.engine import load_bundle
from sentinel.forecast_inference import load_forecast
from sentinel.replay import batches

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "portfolio" / "inputs"
SCENARIOS = (
    ("cache-delay", "Cache latency", "live_holdout", 1),
    ("gateway-error", "Gateway HTTP errors", "live_holdout", 8),
    ("healthy", "Healthy control", "live_holdout", 0),
    ("gateway-ramp", "Gradual gateway latency", "forecast_data", 1),
)


def package():
    TARGET.mkdir(exist_ok=True)
    hashes = {}
    def save(name, content):
        (TARGET / name).write_bytes(content)
        hashes[name] = hashlib.sha256(content).hexdigest()

    for name, source, validate in (
        ("diagnosis.joblib.gz", "live_ml/models.joblib", load_bundle),
        ("forecast.joblib.gz", "forecast_ml/model.joblib", load_forecast),
    ):
        path = ROOT / "artifacts" / source
        with warnings.catch_warnings():
            warnings.simplefilter("error", InconsistentVersionWarning)
            validate(path)
        save(name, gzip.compress(path.read_bytes(), mtime=0))

    recordings = []
    for key, title, capture, episode in SCENARIOS:
        folder = ROOT / "artifacts" / capture
        label = next(r for r in json.loads((folder / "incidents.json").read_text()) if r["episode"] == episode)
        recordings.append({"id": key, "title": title, "capture": capture, "episode": episode,
                           "fault": label["fault"], "root": label["root"],
                           "onset_tick": label["onset_tick"], "recovery_tick": label["recovery_tick"],
                           "batches": list(batches(folder, episode))})
    save("recordings.json", json.dumps(recordings, allow_nan=False, indent=1).encode() + b"\n")
    manifest = {"python": list(sys.version_info[:2]), "versions": {
        p: version(p) for p in ("scikit-learn", "joblib", "pandas", "numpy", "scipy", "cloudpickle")
    }, "sha256": hashes}
    (TARGET / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    package()
