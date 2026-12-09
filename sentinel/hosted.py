"""Authenticated live experiment API for a single Render Docker instance."""
from collections import deque
from contextlib import asynccontextmanager
from hashlib import sha256
import json
import logging
import os
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import JSONResponse
from psycopg import OperationalError
from psycopg_pool import PoolTimeout

from .engine import Engine, LabScenario, ReviewUpdate, TelemetryBatch
from .forecast_inference import predict_forecast
from .hosted_models import load_models
from .lab import Lab, LabBusy
from .live import collect
from .postgres import PostgresStore

logger = logging.getLogger(__name__)
DNS = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*")


def start_worker_group(base_port):
    # Fork only inside a fresh stdlib interpreter, never in the multithreaded ML process.
    return subprocess.Popen([sys.executable, "-S", "-m", "sentinel.hosted_services", str(base_port)],
                            start_new_session=True, env={"PATH": os.defpath, "PYTHONUNBUFFERED": "1",
                                                         "PYTHONDONTWRITEBYTECODE": "1"})


def hosted_collect(**params):
    with TemporaryDirectory(prefix="sentinel-live-") as folder:
        params["out"] = folder
        return collect(**params, deadline=time.monotonic()+210, startup_timeout=90,
                       start_worker_group=start_worker_group)


class LiveRuns:
    def __init__(self, store, diagnosis, forecast):
        self.store = store
        self.diagnosis = diagnosis
        self.forecast = forecast
        self.active = None
        self.owner = None
        self.lab = Lab(None, self.ingest, self.read, self.finish, collector=hosted_collect)

    def start(self, owner, scenario):
        def allocate(experiment):
            engine = Engine(self.diagnosis)
            view = engine.create(experiment)
            self.store.reserve(owner, engine.get(view["session_id"]))
            self.owner, self.active = owner, engine
            return view
        try:
            return self.lab.start(scenario.service, scenario.fault, create_session=allocate)
        except LabBusy as exc:
            raise HTTPException(409, "An experiment is already running.") from exc

    def status(self, owner):
        with self.lab.lock:
            value = self.lab.status()
            if self.owner == owner:
                return value
            return {"status": "busy" if value["status"] == "running" else "idle"}

    def ingest(self, sid, batch):
        result = self.active.ingest(sid, TelemetryBatch.model_validate(batch))
        try:
            forecast = predict_forecast(self.active.get(sid).rows, self.forecast)
        except Exception:
            logger.exception("Experimental forecast unavailable")
            forecast = {"status":"unavailable","score":None}
        self.store.append(self.owner, sid, result, forecast)

    def read(self, sid):
        return self.active.view(self.active.get(sid))

    def finish(self, sid, verdict):
        self.store.finish(self.owner, sid, verdict)


def operators(raw):
    accounts = json.loads(raw)
    if not isinstance(accounts, dict) or not 1 <= len(accounts) <= 32:
        raise ValueError("Configure 1 to 32 named operator key hashes")
    for name, digest in accounts.items():
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", name) or not isinstance(digest,str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("Invalid operator name or SHA-256 digest")
    keys = {digest:name for name,digest in accounts.items()}
    if len(keys) != len(accounts):
        raise ValueError("Each operator needs a distinct key")
    return keys


def app_factory():
    host = os.environ.get("SENTINEL_PUBLIC_HOST") or os.environ["RENDER_EXTERNAL_HOSTNAME"]
    origin = os.environ["SENTINEL_FRONTEND_ORIGIN"]
    url = urlsplit(origin)
    local = url.hostname in ("127.0.0.1","localhost")
    if not DNS.fullmatch(host) or not DNS.fullmatch(url.hostname or "") or url.username is not None or (
        origin != f"{url.scheme}://{url.netloc}" or url.scheme != "https" and not (local and url.scheme == "http")
    ):
        raise ValueError("Set an exact API hostname and HTTPS frontend origin")
    keys = operators(os.environ["SENTINEL_OPERATOR_HASHES"])
    # Fixed key set bounds the limiter's memory, including unrecognized tokens.
    recent = {principal:deque() for principal in [*keys.values(), "*"]}

    @asynccontextmanager
    async def lifespan(app):
        diagnosis, forecast = load_models()
        store = PostgresStore(os.environ["DATABASE_URL"])
        runs = LiveRuns(store, diagnosis, forecast)
        app.state.store, app.state.runs = store, runs
        try:
            yield
        finally:
            runs.lab.close()
            store.pool.close()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    @app.middleware("http")
    async def authenticate(request, call_next):
        if request.url.path == "/health" and request.method == "GET":
            return await call_next(request)
        supplied = request.headers.get("authorization","")
        bearer = supplied.removeprefix("Bearer ")
        principal = keys.get(sha256(bearer.encode()).hexdigest()) if supplied != bearer and len(bearer)<=128 else None
        now = time.monotonic()
        history = recent[principal or "*"]
        while history and history[0] <= now-60:
            history.popleft()
        if len(history) >= (240 if principal else 60):
            return JSONResponse({"detail":"Request limit reached."}, 429, headers={"Retry-After":"60"})
        history.append(now)
        if not principal:
            return JSONResponse({"detail":"A valid operator key is required."}, 401,
                                headers={"WWW-Authenticate":"Bearer"})
        if request.headers.get("origin") not in (None, origin):
            return JSONResponse({"detail":"Untrusted browser origin."}, 403)
        if request.method in ("POST","PUT"):
            length = request.headers.get("content-length","")
            if not length.isdigit() or len(length)>5 or int(length)>16384:
                return JSONResponse({"detail":"A bounded JSON body is required."}, 413)
        request.state.owner = principal
        response = await call_next(request)
        response.headers["Cache-Control"] = "private, no-store"
        return response

    app.add_middleware(CORSMiddleware, allow_origins=[origin], allow_methods=["GET","POST","PUT","DELETE"],
                       allow_headers=["Authorization","Content-Type"])
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[host], www_redirect=False)

    @app.exception_handler(PoolTimeout)
    @app.exception_handler(OperationalError)
    async def database_unavailable(request, exc):
        return JSONResponse({"detail":"Database unavailable. Please retry."}, 503)

    @app.get("/health")
    def health():
        return {"status":"ready","lab_enabled":True,"forecast_enabled":True,"history_persistent":True,
                "mode":"hosted-live","storage":"PostgreSQL"}

    @app.get("/identity")
    def identity(request: Request):
        return {"operator":request.state.owner}

    @app.get("/lab")
    def lab(request: Request):
        return app.state.runs.status(request.state.owner)

    @app.post("/lab", status_code=202)
    def start(scenario: LabScenario, request: Request):
        return app.state.runs.start(request.state.owner, scenario)

    @app.get("/sessions")
    def sessions(request: Request):
        return {"sessions":app.state.store.summaries(request.state.owner)}

    @app.get("/sessions/{sid}")
    def session(sid: str, request: Request):
        return app.state.store.get(request.state.owner, sid)

    @app.get("/sessions/{sid}/forecast")
    def forecast(sid: str, request: Request):
        return app.state.store.forecast(request.state.owner, sid)

    @app.put("/sessions/{sid}/review")
    def review(sid: str, update: ReviewUpdate, request: Request):
        return app.state.store.review(request.state.owner, sid, update)

    @app.delete("/sessions/{sid}")
    def delete(sid: str, request: Request):
        app.state.store.delete(request.state.owner, sid)
        return {"deleted":True}

    return app
