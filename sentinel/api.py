"""M05a — loopback-only inference service for measured HTTP telemetry.

Run: python -m uvicorn sentinel.api:app --host 127.0.0.1 --port 8000
One first-alert incident per session; start a new session for each experiment.
"""
from contextlib import asynccontextmanager
import logging
import os
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import JSONResponse

# Preserve the original local API module's inference imports for existing callers.
from .engine import (Engine, MAX_SESSIONS, MAX_TICKS, Service, ServiceMetric,
                     Session, TelemetryBatch, initial_review, load_bundle, validate_bundle)
from .live import SERVICES, DEPENDENCIES
from .forecast_inference import load_forecast, validate_forecast, predict_forecast
from .lab import Lab, LabBusy
from .storage import SessionStore

logger = logging.getLogger(__name__)

LOCAL_ORIGINS = {"http://localhost:3000","http://127.0.0.1:3000","http://localhost:8000","http://127.0.0.1:8000"}


class LabScenario(BaseModel):
    model_config = ConfigDict(extra="forbid")
    service: Service
    fault: Literal["none","delay","error"]


class ReviewUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=0, strict=True)
    status: Literal["open", "investigating", "resolved"]
    note: str = Field(max_length=2000)


def create_app(bundle=None, forecast_bundle=None, lab_enabled=None, storage_path=None):
    @asynccontextmanager
    async def lifespan(app):
        path=storage_path if storage_path is not None else (os.environ.get("SENTINEL_DB_PATH","artifacts/sentinel.sqlite3") if bundle is None else None)
        store=SessionStore(path) if path else None
        app.state.engine=Engine(bundle if bundle is not None else load_bundle(
            Path(os.environ.get("SENTINEL_MODEL_PATH","artifacts/live_ml/models.joblib"))),store)
        app.state.forecast = None
        app.state.forecast_error = False
        try:
            path = os.environ.get("SENTINEL_FORECAST_PATH")
            if forecast_bundle is not None:
                app.state.forecast = validate_forecast(forecast_bundle)
            elif path:
                app.state.forecast = load_forecast(Path(path))
        except Exception:
            logger.exception("Experimental forecast failed to load; diagnosis remains available")
            app.state.forecast_error = True
        enabled=(os.environ.get("SENTINEL_ENABLE_LAB")=="1" if lab_enabled is None else lab_enabled)
        e=app.state.engine
        def read(sid):
            with e.lock:
                return e.view(e.get(sid))
        app.state.lab=Lab(e.create,lambda sid,b:e.ingest(sid,TelemetryBatch.model_validate(b)),
                          read,e.finish_experiment) if enabled else None
        try:
            yield
        finally:
            if app.state.lab is not None:
                app.state.lab.close()

    app=FastAPI(title="SENTINEL inference",version="0.8.0",lifespan=lifespan)
    app.add_middleware(CORSMiddleware,
                       allow_origins=["http://localhost:3000","http://127.0.0.1:3000"],
                       allow_methods=["GET","POST","PUT","DELETE"],allow_headers=["Content-Type"])

    @app.middleware("http")
    async def guard_browser_writes(request:Request,call_next):
        origin=request.headers.get("origin")
        if request.method not in ("GET","HEAD","OPTIONS"):
            peer = request.client.host if request.client else None
            if peer not in ("127.0.0.1", "::1") and not (bundle is not None and peer == "testclient"):
                return JSONResponse({"detail":"local connections required"},status_code=403)
            if origin is not None and origin not in LOCAL_ORIGINS:
                return JSONResponse({"detail":"untrusted browser origin"},status_code=403)
        return await call_next(request)

    # Protect local browser clients from hostile Host headers (DNS rebinding).
    # TestClient uses testserver; only injected test bundles may use that host.
    app.add_middleware(TrustedHostMiddleware,
                       allowed_hosts=["127.0.0.1","localhost"]+(["testserver"] if bundle is not None else []))

    def engine(request):
        return request.app.state.engine

    @app.get("/health")
    def health(request:Request):
        e=engine(request)
        return {"status":"ready","model":"graph_features_rf","detector":"supervised_random_forest",
                "calibration_ticks":e.calibration,"threshold":e.threshold,"persistence":e.persistence,
                "history_persistent":e.store is not None,
                "lab_enabled":request.app.state.lab is not None,
                "forecast_enabled":request.app.state.forecast is not None,
                "forecast_load_error":request.app.state.forecast_error,
                "scope":"controlled fixed-topology HTTP experiment; one first alert per session"}

    @app.get("/lab")
    def lab_status(request:Request):
        lab=request.app.state.lab
        return lab.status() if lab is not None else {"status":"disabled"}

    @app.post("/lab",status_code=202)
    def lab_start(scenario:LabScenario,request:Request):
        # This opt-in endpoint controls only the fixed loopback service lab.
        lab=request.app.state.lab
        if lab is None:
            raise HTTPException(403,"local lab is disabled")
        if engine(request).calibration>5:
            raise HTTPException(409,"model calibration exceeds lab warm-up")
        try:
            return lab.start(scenario.service,scenario.fault)
        except LabBusy as exc:
            raise HTTPException(409,str(exc)) from exc

    @app.get("/topology")
    def topology():
        return {"services":list(SERVICES),"edges":[{"caller":s,"dependency":d}
                    for s in SERVICES for d in DEPENDENCIES[s]]}

    @app.get("/sessions")
    def list_sessions(request:Request):
        e=engine(request)
        with e.lock:
            return {"sessions":[{"session_id":s.id,"batches":len(s.timeline),"created_at":s.created_at,"archived":s.archived,
                    "root_candidate":s.incident["root_candidate"] if s.incident else None,
                    "review_revision":s.review["revision"],
                    "experiment_status":s.experiment["status"] if s.experiment else None,
                    "review_status":s.review["status"] if s.incident else None}
                    for s in reversed(list(e.sessions.values()))]}

    @app.post("/sessions",status_code=201)
    def create(request:Request):
        return engine(request).create()

    @app.get("/sessions/{sid}")
    def get(sid:str,request:Request):
        e=engine(request)
        with e.lock:
            return e.view(e.get(sid))

    @app.get("/sessions/{sid}/forecast")
    def forecast(sid:str,request:Request):
        e=engine(request)
        with e.lock:
            session=e.get(sid)
            if session.archived:
                return {"status":"unavailable","score":None,"reason":"Forecast recomputation is disabled for archived sessions."}
            rows=list(session.rows)
        if request.app.state.forecast_error:
            return {"status":"unavailable","score":None,"reason":"Forecast artifact failed to load."}
        try:
            return predict_forecast(rows,request.app.state.forecast)
        except Exception:
            logger.exception("Experimental forecast inference failed")
            return {"status":"unavailable","score":None,"reason":"Forecast inference unavailable for this session."}

    @app.put("/sessions/{sid}/review")
    def review(sid: str, update: ReviewUpdate, request: Request):
        return engine(request).review_incident(sid, update)

    @app.delete("/sessions/{sid}")
    def delete(sid:str,request:Request):
        e=engine(request)
        with e.lock:
            s = e.get(sid)
            if s.experiment and s.experiment["status"] == "running":
                raise HTTPException(409,"cannot delete a running lab session")
            if e.store is not None:
                e.store.delete(sid)
            del e.sessions[sid]
        return {"deleted":True}

    @app.post("/sessions/{sid}/telemetry")
    def ingest(sid:str,batch:TelemetryBatch,request:Request):
        return engine(request).ingest(sid,batch)

    return app


app=create_app()
