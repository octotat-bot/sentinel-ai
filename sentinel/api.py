"""M05a — loopback-only inference service for measured HTTP telemetry.

Run: python -m uvicorn sentinel.api:app --host 127.0.0.1 --port 8000
One first-alert incident per session; start a new session for each experiment.
"""
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
import math
import logging
import os
from pathlib import Path
from threading import RLock
from typing import Literal
from uuid import uuid4

import joblib
import pandas as pd
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .live import SERVICES, DEPENDENCIES
from .live_ml import OWN, GRAPH, GLOBAL, features, global_features
from .forecast_inference import load_forecast, validate_forecast, predict_forecast
from .lab import Lab, LabBusy
from .storage import SessionStore

logger = logging.getLogger(__name__)

Service = Literal["gateway","orders","auth","payments","database","cache"]
MAX_SESSIONS = 32
MAX_TICKS = 300
LOCAL_ORIGINS = {"http://localhost:3000","http://127.0.0.1:3000","http://localhost:8000","http://127.0.0.1:8000"}


class ServiceMetric(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    service: Service
    request_count: int = Field(ge=0,le=1000000,strict=True)
    error_count: int = Field(ge=0,le=1000000,strict=True)
    error_rate: float | None = Field(default=None,ge=0,le=1)
    latency_mean_ms: float | None = Field(default=None,ge=0,le=1000000)
    latency_p95_ms: float | None = Field(default=None,ge=0,le=1000000)

    @model_validator(mode="after")
    def validate_metric(self):
        if self.error_count > self.request_count:
            raise ValueError("error_count exceeds request_count")
        values = (self.error_rate,self.latency_mean_ms,self.latency_p95_ms)
        if self.request_count == 0:
            if any(v is not None for v in values):
                raise ValueError("zero traffic requires null error_rate and latencies")
        elif any(v is None for v in values):
            raise ValueError("observed traffic requires rate and latencies")
        elif not math.isclose(self.error_rate,self.error_count/self.request_count,
                              rel_tol=1e-6,abs_tol=1e-8):
            raise ValueError("error_rate must equal error_count / request_count")
        return self


class LabScenario(BaseModel):
    model_config = ConfigDict(extra="forbid")
    service: Service
    fault: Literal["none","delay","error"]


class ReviewUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=0, strict=True)
    status: Literal["open", "investigating", "resolved"]
    note: str = Field(max_length=2000)


def initial_review():
    return {"revision": 0, "status": "open", "note": "", "updated_at": None}


class TelemetryBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tick: int = Field(ge=0,lt=MAX_TICKS,strict=True)
    services: list[ServiceMetric] = Field(min_length=6,max_length=6)

    @model_validator(mode="after")
    def validate_services(self):
        if set(x.service for x in self.services)!=set(SERVICES):
            raise ValueError("exactly one metric record per service is required")
        return self


def validate_bundle(bundle):
    expected={"own_features":OWN,"graph_features":GRAPH,"global_features":GLOBAL}
    for k,v in expected.items():
        if list(bundle[k]) != list(v):
            raise ValueError("incompatible model feature contract: "+k)
    for key,cols in (("detector",GLOBAL),("graph_ranker",OWN+GRAPH)):
        model=bundle[key]
        if list(model.classes_)!=[0,1] or list(model.feature_names_in_)!=list(cols):
            raise ValueError("incompatible model: "+key)
    if not 0<=float(bundle["threshold"])<=1 or not 1<=int(bundle["persistence"])<=10:
        raise ValueError("invalid alert policy")
    if not 2<=int(bundle["calibration"])<MAX_TICKS:
        raise ValueError("invalid calibration")
    return bundle


def load_bundle(path):
    # joblib is executable serialization. Load only locally generated trusted files.
    return validate_bundle(joblib.load(path))


@dataclass
class Session:
    id: str
    rows: list = field(default_factory=list)
    timeline: list = field(default_factory=list)
    incident: dict | None = None
    streak: int = 0
    created_at: str = field(default_factory=lambda:datetime.now(timezone.utc).isoformat())
    policy: dict = field(default_factory=dict)
    archived: bool = False
    review: dict = field(default_factory=initial_review)
    experiment: dict | None = None


class Engine:
    def __init__(self,bundle,store=None):
        self.bundle=validate_bundle(bundle)
        self.sessions={}
        self.lock=RLock()
        self.calibration=int(bundle["calibration"])
        self.threshold=float(bundle["threshold"])
        self.persistence=int(bundle["persistence"])
        self.store=store
        if store is not None:
            for sid,created,payload in store.load():
                timeline=payload["timeline"]
                experiment = payload.get("experiment")
                if experiment and experiment["status"] == "running":
                    experiment = {**experiment, "status": "interrupted"}
                self.sessions[sid]=Session(id=sid,created_at=created,
                    timeline=timeline,incident=payload["incident"],streak=payload["streak"],
                    policy=payload["policy"],archived=True,
                    review=payload.get("review", initial_review()), experiment=experiment)

    def persist(self,s,timeline,incident,streak):
        if self.store is not None:
            self.store.save(s.id,s.created_at,{"timeline":timeline,"incident":incident,
                            "streak":streak,"policy":s.policy,
                            "review":s.review,"experiment":s.experiment})

    def create(self, experiment=None):
        with self.lock:
            if len(self.sessions)>=MAX_SESSIONS:
                raise HTTPException(409,"session limit reached; delete an old session")
            s=Session(uuid4().hex,experiment=experiment,policy={"calibration_ticks":self.calibration,
                      "threshold":self.threshold,"persistence":self.persistence})
            self.persist(s,[],None,0)
            self.sessions[s.id]=s
            return self.view(s)

    def get(self,sid):
        if sid not in self.sessions:
            raise HTTPException(404,"session not found")
        return self.sessions[sid]

    def view(self,s):
        latest=s.timeline[-1] if s.timeline else None
        return {"session_id":s.id,"next_tick":len(s.timeline),
                **s.policy,"created_at":s.created_at,"archived":s.archived,"latest":latest,
                "incident":s.incident,"timeline":list(s.timeline),
                "review":s.review if s.incident else None,"experiment":s.experiment}

    def save_metadata(self, session):
        # Called under the engine lock. Publish the replacement only after commit.
        self.persist(session, session.timeline, session.incident, session.streak)
        self.sessions[session.id] = session

    def review_incident(self, sid, update):
        with self.lock:
            session = self.get(sid)
            if not session.incident:
                raise HTTPException(409, "This session has no recorded incident.")
            if session.review["revision"] != update.revision:
                raise HTTPException(409, "The review has changed. Load the latest review before saving.")
            review = {"status": update.status, "note": update.note.strip(),
                      "revision": update.revision + 1, "updated_at": datetime.now(timezone.utc).isoformat()}
            self.save_metadata(replace(session, review=review))
            return review

    def finish_experiment(self, sid, fields):
        with self.lock:
            session = self.get(sid)
            self.save_metadata(replace(session, experiment={**session.experiment, **fields}))

    def ingest(self,sid,batch):
        with self.lock:
            s=self.get(sid)
            if s.archived:
                raise HTTPException(409,"restored sessions are read-only; create a new session")
            if batch.tick!=len(s.timeline):
                raise HTTPException(409,f"expected tick {len(s.timeline)}")
            if batch.tick<self.calibration and any(
                    m.request_count==0 or m.error_count>0 for m in batch.services):
                raise HTTPException(422,"calibration requires healthy observed traffic")
            metrics=[m.model_dump() for m in batch.services]
            candidate=s.rows+[dict(episode=0,tick=batch.tick,**m) for m in metrics]
            score=None
            streak=s.streak
            incident=s.incident
            ranked=[]
            status="calibrating"
            if batch.tick>=self.calibration:
                f=features(pd.DataFrame(candidate),self.calibration)
                current=f[f.tick==batch.tick].copy()
                g=global_features(current)
                score=float(self.bundle["detector"].predict_proba(g[GLOBAL])[0,1])
                streak=streak+1 if score>=self.threshold else 0
                status="suspected" if streak else "normal"
                current["rank_score"]=self.bundle["graph_ranker"].predict_proba(
                    current[OWN+GRAPH])[:,1]
                current=current.sort_values(["rank_score","service"],ascending=[False,True])
                for row in current.itertuples():
                    ranked.append({"service":row.service,"score":float(row.rank_score),
                        "evidence":{"latency_ratio":None if row.latency_missing else float(row.latency_ratio),
                                    "error_rate_delta":float(row.error_delta),
                                    "traffic_ratio":float(row.count_ratio),
                                    "no_traffic":bool(row.no_traffic),
                                    "dependency_error_delta_max":float(row.dep_error_delta_max),
                                    "caller_error_delta_max":float(row.caller_error_delta_max)},
                        "dependencies":list(DEPENDENCIES[row.service])})
                if incident is None and streak>=self.persistence:
                    incident={"first_alert_tick":batch.tick,"detector_score":score,
                              "root_candidate":ranked[0]["service"],
                              "ranking":ranked,
                              "recommendation":"Inspect the ranked service and its dependencies using the measured evidence before making changes.",
                              "note":"Scores are uncalibrated model outputs; this is a diagnosis candidate, not confirmed causality."}
                if incident is not None:
                    status="incident_recorded"
            entry={"tick":batch.tick,"status":status,"detector_score":score,
                   "streak":streak,"services":metrics,"ranking":ranked}
            # Persist atomically before advancing in-memory state.
            self.persist(s,s.timeline+[entry],incident,streak)
            s.rows=candidate
            s.timeline.append(entry)
            s.streak=streak
            s.incident=incident
            return {"session_id":sid,"next_tick":batch.tick+1,"latest":entry,"incident":incident}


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
