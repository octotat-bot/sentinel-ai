"""Load the release-pinned local model bytes used by the hosted worker."""
from hashlib import sha256
from importlib.metadata import version
from io import BytesIO
import json
from pathlib import Path
import sys

import joblib
from .engine import validate_bundle
from .forecast_inference import validate_forecast

INPUTS = Path(__file__).resolve().parents[1] / "portfolio/inputs"


def load_models(inputs=INPUTS):
    manifest = json.loads((inputs / "manifest.json").read_text())
    if list(sys.version_info[:2]) != manifest["python"]:
        raise RuntimeError("Python version differs from the packaged model runtime")
    for name, required in manifest["versions"].items():
        if version(name) != required:
            raise RuntimeError(f"Model runtime requires {name}=={required}")

    def verified(name):
        content = (inputs / name).read_bytes()
        if sha256(content).hexdigest() != manifest["sha256"][name]:
            raise RuntimeError("Public input checksum mismatch: " + name)
        return content

    # The checked-in manifest and model bytes share the repository's trust boundary.
    # Verify the exact bytes before joblib deserializes them. No request supplies a path.
    diagnosis = validate_bundle(joblib.load(BytesIO(verified("diagnosis.joblib.gz"))))
    forecast = validate_forecast(joblib.load(BytesIO(verified("forecast.joblib.gz"))))
    return diagnosis, forecast
