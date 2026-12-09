"""Bounded opt-in experiment controller for the local SENTINEL lab."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import RLock, Event
from uuid import uuid4
import logging

from .live import collect, SERVICES

logger=logging.getLogger(__name__)


class LabBusy(RuntimeError):
    pass


class Lab:
    def __init__(self,create_session,ingest,read_session,finish_experiment,collector=collect,delay=.65):
        self.create_session=create_session
        self.ingest=ingest
        self.read_session=read_session
        self.finish_experiment=finish_experiment
        self.collector=collector
        self.delay=delay
        self.lock=RLock()
        self.pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix="sentinel-lab")
        self.stop=Event()
        self.current=None

    def status(self):
        with self.lock:
            return dict(self.current) if self.current else {"status":"idle"}

    def start(self,service,fault, *, create_session=None):
        if fault not in ("none","delay","error") or service not in SERVICES:
            raise ValueError("unsupported scenario")
        with self.lock:
            if self.stop.is_set() or (self.current and self.current["status"]=="running"):
                raise LabBusy("An experiment is already running or the lab is closing.")
            root=None if fault=="none" else service
            run_id=uuid4().hex
            allocate = create_session or self.create_session
            sid=allocate({"run_id":run_id,"status":"running",
                                     "fault":fault,"selected_service":root})["session_id"]
            self.current={"status":"running","run_id":run_id,"session_id":sid,
                          "phase":"starting","batches":0,"total_batches":14,
                          "fault":fault,"selected_service":root}
            self.pool.submit(self._run,run_id,sid,root,fault)
            return dict(self.current)

    def _run(self,run_id,sid,root,fault):
        def update(**fields):
            with self.lock:
                self.current.update(fields)

        def on_batch(ep,tick,metrics):
            if self.stop.is_set():
                raise InterruptedError("lab closing")
            self.ingest(sid,{"tick":tick,"services":metrics})
            phase="baseline" if tick<5 else "fault window" if tick<11 else "post-intervention"
            if fault=="none" and tick>=5:
                phase="healthy control"
            update(batches=tick+1,phase=phase)
            if self.stop.wait(self.delay):
                raise InterruptedError("lab closing")
        try:
            self.collector(out=Path("artifacts/lab")/run_id,episodes=1,
                           requests=4,warmup=5,fault_ticks=6,recovery=3,
                           base_port=18700,scenario=(root,fault),on_batch=on_batch)
            incident=self.read_session(sid).get("incident")
            predicted=incident["root_candidate"] if incident else None
            alert_tick=incident["first_alert_tick"] if incident else None
            if fault=="none":
                outcome="healthy clear" if incident is None else "false alert"
            elif incident is None:
                outcome="missed incident"
            elif not 5<=alert_tick<11:
                outcome="early or late alert"
            else:
                outcome="correct root" if predicted==root else "incorrect root"
            verdict = dict(status="complete", predicted_service=predicted,
                           alert_tick=alert_tick, outcome=outcome)
            self.finish_experiment(sid, verdict)
            update(phase="finished", **verdict)
        except Exception:
            logger.exception("Local lab experiment stopped")
            try:
                self.finish_experiment(sid, {"status": "failed"})
            except Exception:
                logger.exception("Could not save terminal experiment status")
            update(status="failed",phase="stopped",
                   error="Experiment stopped. Check backend logs, port availability and session limits.")

    def close(self):
        self.stop.set()
        self.pool.shutdown(wait=True,cancel_futures=True)
