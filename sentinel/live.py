"""Local process-based HTTP microservices and measured request telemetry (M03a).

No external targets or dependencies. Fault controls bind to loopback only.
Run: python -m sentinel.live collect --episodes 12
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import signal
from pathlib import Path
import random
import socket
import statistics
import subprocess
import sys
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, ProxyHandler, build_opener

SERVICES = ("gateway", "orders", "auth", "payments", "database", "cache")
DEPENDENCIES = {
    "gateway": ("orders", "auth"), "orders": ("payments", "database"),
    "auth": ("cache",), "payments": ("database",),
    "database": (), "cache": (),
}
METRIC_FIELDS = ("request_count", "error_count", "error_rate", "latency_mean_ms", "latency_p95_ms")


# Internal HTTP must always go directly to loopback, including on hosts with a proxy configured.
LOCAL_HTTP = build_opener(ProxyHandler({}))


def call(port, path="/work", body=None, timeout=4):
    payload = None if body is None else json.dumps(body).encode()
    req = Request(f"http://127.0.0.1:{port}{path}", data=payload,
                  headers={"Content-Type": "application/json"})
    try:
        with LOCAL_HTTP.open(req, timeout=timeout) as res:
            return res.status, json.loads(res.read())
    except HTTPError as exc:
        return exc.code, json.loads(exc.read())
    except (URLError, TimeoutError, OSError):
        return 599, {}


class State:
    def __init__(self):
        self.lock = threading.Lock()
        self.fault = "none"
        self.delay_ms = 120.
        self.samples = []

    def record(self, status, elapsed):
        with self.lock:
            self.samples.append((status, elapsed))

    def set_fault(self, fault, delay_ms=120.):
        if fault not in ("none", "delay", "error"):
            raise ValueError("unknown fault")
        if isinstance(delay_ms,bool) or not isinstance(delay_ms,(int,float)) or not 0 <= delay_ms <= 180:
            raise ValueError("delay_ms must be a finite number between 0 and 180")
        with self.lock:
            self.fault = fault
            self.delay_ms = float(delay_ms)

    def snapshot(self):
        with self.lock:
            samples, self.samples = self.samples, []
        latencies = sorted(s[1] for s in samples)
        n = len(samples)
        errors = sum(s[0] >= 400 for s in samples)
        # Nearest-rank percentile. Empty traffic is missing data, not zero latency.
        return dict(request_count=n, error_count=errors,
                    error_rate=errors/n if n else None,
                    latency_mean_ms=statistics.mean(latencies) if n else None,
                    latency_p95_ms=latencies[(95*n+99)//100-1] if n else None)


def serve(service, base_port):
    state = State()
    ports = {s: base_port+i for i, s in enumerate(SERVICES)}

    class Handler(BaseHTTPRequestHandler):
        def parse_request(self):
            if not super().parse_request():
                return False
            # These workers are only called by the Python collector and peers.
            if (self.headers.get("Host") != f"127.0.0.1:{ports[service]}"
                    or "Origin" in self.headers or "Sec-Fetch-Site" in self.headers):
                self.respond(403, {"error": "local collector requests only"})
                return False
            return True

        def log_message(self, *args):
            pass

        def respond(self, status, value):
            data = json.dumps(value).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_POST(self):
            if self.path != "/fault":
                return self.respond(404, {})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 1024:
                    raise ValueError("invalid payload length")
                body = json.loads(self.rfile.read(length))
                state.set_fault(body["fault"],body.get("delay_ms",120.))
            except (ValueError, KeyError, TypeError, AttributeError):
                return self.respond(400, {"error":"invalid fault"})
            self.respond(200, {"ok":True})

        def do_GET(self):
            if self.path == "/health":
                return self.respond(200, {"service":service})
            if self.path == "/metrics":
                return self.respond(200, state.snapshot())
            if self.path != "/work":
                return self.respond(404, {})
            start = time.perf_counter()
            with state.lock:
                fault = state.fault
                delay_ms = state.delay_ms
            # Actual HTTP latency and responses are measured, not generated values.
            time.sleep(.003)
            if fault == "delay":
                time.sleep(delay_ms/1000.)
            if fault == "error":
                status = 503
            else:
                downstream = [call(ports[dep])[0] for dep in DEPENDENCIES[service]]
                status = 502 if any(s >= 400 for s in downstream) else 200
            state.record(status, (time.perf_counter()-start)*1000)
            self.respond(status, {"service":service})

    server = ThreadingHTTPServer(("127.0.0.1", ports[service]), Handler)
    server.serve_forever()


def forecast_schedule(kind, rng, warmup, fault_ticks, recovery):
    """Bounded, randomized latency interventions; never model inputs."""
    total=warmup+fault_ticks+recovery
    values=[0.]*total
    if kind=="none":
        return values
    start=warmup+rng.randint(0,3)
    length=rng.randint(5,8)
    peak=rng.uniform(65,150)
    if kind=="ramp":
        for i in range(length):
            values[start+i]=peak*(i+1)/length*rng.uniform(.85,1.10)
    elif kind=="pulse":
        length=rng.randint(2,4)
        peak=rng.uniform(5,55)
        for i in range(length):
            values[start+i]=peak*(i+1)/length
    elif kind=="abrupt":
        for i in range(length):
            values[start+i]=peak
    else:
        raise ValueError("unknown forecast scenario")
    return values


def collect(out="artifacts/live", episodes=12, seed=42, base_port=18700,
            requests=4, warmup=5, fault_ticks=6, recovery=3, on_batch=None,
            forecast_profiles=False, scenario=None, deadline=None, start_worker_group=None, startup_timeout=15):
    if scenario is not None:
        root,kind=scenario
        if episodes!=1 or forecast_profiles or kind not in ("none","delay","error") or (kind=="none" and root is not None) or (kind!="none" and root not in SERVICES):
            raise ValueError("invalid single-episode demo scenario")
    if episodes < (1 if scenario is not None else 3) or requests < 1 or min(warmup,fault_ticks,recovery) < 1:
        raise ValueError("invalid episode or phase count")
    if forecast_profiles and (warmup<5 or fault_ticks<12 or recovery<3):
        raise ValueError("forecast profiles require warmup>=5, fault_ticks>=12, recovery>=3")
    if not 1024 <= base_port <= 65530:
        raise ValueError("base port outside permitted range")
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    ports = {s:base_port+i for i,s in enumerate(SERVICES)}
    # Refuse to touch any server already running on these ports.
    for port in ports.values():
        with socket.socket() as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("127.0.0.1",port))
    procs = []
    rng = random.Random(seed)
    telemetry, manifest = [], []
    try:
        if start_worker_group is not None:
            procs.append(start_worker_group(base_port))
        else:
            for s in SERVICES:
                procs.append(subprocess.Popen([sys.executable, "-m", "sentinel.live", "serve",
                                              "--service", s, "--base-port", str(base_port)]))
        ready_by = time.monotonic() + startup_timeout
        pending = set(SERVICES)
        while pending:
            if any(p.poll() is not None for p in procs):
                raise RuntimeError("a service exited during startup")
            for service in tuple(pending):
                remaining = ready_by - time.monotonic()
                if remaining <= 0:
                    raise RuntimeError("readiness timed out: " + ", ".join(sorted(pending)))
                if call(ports[service], "/health", timeout=min(1.5, remaining)) == (200, {"service": service}):
                    pending.remove(service)
            if pending:
                time.sleep(.25)

        def control(service, fault, delay_ms=120.):
            status, _ = call(ports[service],"/fault",{"fault":fault,"delay_ms":delay_ms})
            if status != 200:
                raise RuntimeError(f"fault control failed: {service}")

        def snapshot(service):
            status, value = call(ports[service],"/metrics")
            if status != 200 or not all(k in value for k in METRIC_FIELDS):
                raise RuntimeError(f"telemetry unavailable: {service}")
            return value

        with ThreadPoolExecutor(max_workers=min(requests,8)) as pool:
            for ep in range(episodes):
                # Cycle healthy/delay/error for coverage; vary roots independently.
                kind = (("none","ramp","pulse","abrupt")[ep%4] if forecast_profiles
                        else ("none","delay","error")[ep%3])
                root = None if kind=="none" else rng.choice(SERVICES)
                if scenario is not None:
                    root,kind=scenario
                schedule = forecast_schedule(kind,rng,warmup,fault_ticks,recovery) if forecast_profiles else None
                active = [i for i,v in enumerate(schedule or []) if v>0]
                onset=(active[0] if active else None) if forecast_profiles else (warmup if root else None)
                end=(active[-1]+1 if active else None) if forecast_profiles else (warmup+fault_ticks if root else None)
                manifest.append({"episode":ep,"root":root,"fault":kind,
                                 "onset_tick":onset,"recovery_tick":end})
                for service in SERVICES:
                    control(service,"none")
                    snapshot(service)
                for tick in range(warmup+fault_ticks+recovery):
                    if deadline is not None and time.monotonic() >= deadline:
                        raise TimeoutError("experiment time limit reached")
                    if root and forecast_profiles:
                        value=schedule[tick]
                        control(root,"delay" if value>0 else "none",value)
                    elif root:
                        if tick==warmup:
                            control(root,kind)
                        if tick==warmup+fault_ticks:
                            control(root,"none")
                    start = time.perf_counter()
                    responses = list(pool.map(lambda _:call(ports["gateway"]),range(requests)))
                    if any(status==599 for status,_ in responses):
                        raise RuntimeError("gateway transport failure; adjust local workload")
                    elapsed = time.perf_counter()-start
                    batch=[]
                    for service in SERVICES:
                        metrics = snapshot(service)
                        telemetry.append({"episode":ep,"tick":tick,"service":service,
                                          "interval_seconds":elapsed,**metrics})
                        batch.append({"service":service,**metrics})
                    if on_batch is not None:
                        on_batch(ep,tick,batch)
                print(f"[{ep+1}/{episodes}] {kind} root={root or 'healthy'}",flush=True)
    finally:
        for p in procs:
            if p.poll() is None:
                p.terminate()
        for p in procs:
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                if start_worker_group is None:
                    p.kill()
                else:
                    os.killpg(p.pid, signal.SIGKILL)
                p.wait()

    # Labels live in a separate file and must not be used as inference features.
    with (out/"telemetry.csv").open("w",newline="") as handle:
        writer=csv.DictWriter(handle,fieldnames=["episode","tick","service",
                                                "interval_seconds",*METRIC_FIELDS])
        writer.writeheader()
        writer.writerows(telemetry)
    (out/"incidents.json").write_text(json.dumps(manifest,indent=2)+"\n")
    report={"dataset":"local HTTP fault-injection experiment",
            "seed":seed,"episodes":episodes,"services":len(SERVICES),
            "profile":"forecast" if forecast_profiles else "abrupt_diagnosis",
            "requests_per_batch":requests,
            "ticks_per_episode":warmup+fault_ticks+recovery,
            "telemetry_rows":len(telemetry),
            "http_requests_observed":sum(r["request_count"] for r in telemetry),
            "http_errors_observed":sum(r["error_count"] for r in telemetry),
            "healthy_episodes":sum(m["root"] is None for m in manifest),
            "fault_episodes":sum(m["root"] is not None for m in manifest),
            "metrics":list(METRIC_FIELDS),
            "note":"Requests include dependency calls; no model trained in this capture step."}
    (out/"capture.json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2))
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="command",required=True)
    server=sub.add_parser("serve")
    server.add_argument("--service",choices=SERVICES,required=True)
    capture=sub.add_parser("collect")
    for p in (server,capture):
        p.add_argument("--base-port",type=int,default=18700)
    capture.add_argument("--out",default="artifacts/live")
    capture.add_argument("--episodes",type=int,default=12)
    capture.add_argument("--seed",type=int,default=42)
    capture.add_argument("--requests",type=int,default=4)
    capture.add_argument("--warmup",type=int,default=5)
    capture.add_argument("--fault-ticks",type=int,default=6)
    capture.add_argument("--recovery",type=int,default=3)
    capture.add_argument("--forecast-profiles",action="store_true")
    args=vars(parser.parse_args())
    command=args.pop("command")
    if command=="serve":
        serve(**args)
    else:
        collect(**args)

if __name__=="__main__":
    main()
