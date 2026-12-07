"""Read-only portfolio API. The public process serves a finite set of recorded experiments."""
from contextlib import asynccontextmanager
from hashlib import sha256
from importlib.metadata import version
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

import joblib
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import Response

from .engine import Engine, TelemetryBatch, validate_bundle
from .forecast_inference import predict_forecast, validate_forecast

INPUTS = Path(__file__).resolve().parents[1] / "portfolio/inputs"
DNS_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
HOSTNAME = re.compile(rf"{DNS_LABEL}(?:\.{DNS_LABEL})*")


def infer_recordings(inputs):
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
    catalog = []
    responses = {}
    for record in json.loads(verified("recordings.json")):
        samples = record.pop("batches")
        engine = Engine(diagnosis)
        sid = engine.create()["session_id"]
        predictions = []
        for sample in samples:
            engine.ingest(sid, TelemetryBatch.model_validate(sample))
            predictions.append(predict_forecast(engine.get(sid).rows, forecast))
        session = engine.get(sid)
        info = {**record, "batch_count": len(samples)}
        catalog.append(info)
        result = {"scenario": info, **session.policy, "timeline": session.timeline,
                  "incident": session.incident, "forecasts": predictions}
        responses[info["id"]] = json.dumps(result, separators=(",", ":"), allow_nan=False).encode()
    return catalog, responses


def create_public_app(host, origin):
    if len(host) > 253 or not HOSTNAME.fullmatch(host):
        raise ValueError("Set a single exact public API hostname")
    url = urlsplit(origin)
    local = url.hostname in ("127.0.0.1", "localhost")
    if (url.scheme != "https" and not (local and url.scheme == "http")) or not url.hostname or (
        origin != f"{url.scheme}://{url.netloc}" or url.username is not None or
        not HOSTNAME.fullmatch(url.hostname)
    ):
        raise ValueError("Set an exact HTTPS frontend origin, without a trailing slash")

    @asynccontextmanager
    async def lifespan(app):
        app.state.catalog, app.state.replays = infer_recordings(INPUTS)
        yield

    app = FastAPI(title="SENTINEL recorded replay", lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(CORSMiddleware, allow_origins=[origin], allow_methods=["GET"])
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[host], www_redirect=False)

    @app.get("/health")
    async def health():
        return {"status": "ready", "mode": "recorded-replay"}

    @app.get("/scenarios")
    async def scenarios():
        return app.state.catalog

    @app.get("/scenarios/{key}")
    async def replay(key: str):
        content = app.state.replays.get(key)
        if content is None:
            raise HTTPException(404, "Unknown recording")
        return Response(content, media_type="application/json")

    return app


def app_factory():
    return create_public_app(os.environ.get("SENTINEL_PUBLIC_HOST") or os.environ["RENDER_EXTERNAL_HOSTNAME"],
                             os.environ["SENTINEL_FRONTEND_ORIGIN"])
