"""Local process-based HTTP microservices and measured request telemetry (M03a).

No external targets or dependencies. Fault controls bind to loopback only.
Run: python -m sentinel.live collect --episodes 12
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import random
import socket
import statistics
import subprocess
import sys
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

SERVICES = ("gateway", "orders", "auth", "payments", "database", "cache")
DEPENDENCIES = {
    "gateway": ("orders", "auth"), "orders": ("payments", "database"),
    "auth": ("cache",), "payments": ("database",),
    "database": (), "cache": (),
}
METRIC_FIELDS = ("request_count", "error_count", "error_rate", "latency_mean_ms", "latency_p95_ms")


def call(port, path="/work", body=None, timeout=4):
    payload = None if body is None else json.dumps(body).encode()
    req = Request(f"http://127.0.0.1:{port}{path}", data=payload,
                  headers={"Content-Type": "application/json"})
    try:
        with urlopen(req, timeout=timeout) as res:
            return res.status, json.loads(res.read())
    except HTTPError as exc:
        return exc.code, json.loads(exc.read())
    except (URLError, TimeoutError, OSError):
        return 599, {}


class State:
    def __init__(self):
        self.lock = threading.Lock()
        self.fault = "none"
        self.samples = []

    def record(self, status, elapsed):
        with self.lock:
            self.samples.append((status, elapsed))

    def set_fault(self, fault):
        if fault not in ("none", "delay", "error"):
            raise ValueError("unknown fault")
        with self.lock:
            self.fault = fault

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
                state.set_fault(json.loads(self.rfile.read(length))["fault"])
            except (ValueError, KeyError, TypeError):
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
            # Actual HTTP latency and responses are measured, not generated values.
            time.sleep(.003)
            if fault == "delay":
                time.sleep(.12)
            if fault == "error":
                status = 503
            else:
                downstream = [call(ports[dep])[0] for dep in DEPENDENCIES[service]]
                status = 502 if any(s >= 400 for s in downstream) else 200
            state.record(status, (time.perf_counter()-start)*1000)
            self.respond(status, {"service":service})

    server = ThreadingHTTPServer(("127.0.0.1", ports[service]), Handler)
    server.serve_forever()


def collect(out="artifacts/live", episodes=12, seed=42, base_port=18700,
            requests=4, warmup=5, fault_ticks=6, recovery=3, on_batch=None):
    if episodes < 3 or requests < 1 or min(warmup,fault_ticks,recovery) < 1:
        raise ValueError("need >=3 episodes, positive phase lengths and requests")
    if not 1024 <= base_port <= 65530:
        raise ValueError("base port outside permitted range")
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    ports = {s:base_port+i for i,s in enumerate(SERVICES)}
    # Refuse to touch any server already running on these ports.
    for port in ports.values():
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",port))
    procs = []
    rng = random.Random(seed)
    telemetry, manifest = [], []
    try:
        for s in SERVICES:
            procs.append(subprocess.Popen([sys.executable, "-m", "sentinel.live",
                                          "serve", "--service", s, "--base-port", str(base_port)]))
        deadline = time.monotonic()+15
        while True:
            if any(p.poll() is not None for p in procs):
                raise RuntimeError("a service exited during startup")
            if all(call(ports[s],"/health",timeout=.3)==(200,{"service":s}) for s in SERVICES):
                break
            if time.monotonic() > deadline:
                raise RuntimeError("services failed readiness checks")
            time.sleep(.1)

        def control(service, fault):
            status, _ = call(ports[service],"/fault",{"fault":fault})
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
                kind = ("none","delay","error")[ep%3]
                root = None if kind=="none" else rng.choice(SERVICES)
                manifest.append({"episode":ep,"root":root,"fault":kind,
                                 "onset_tick":None if root is None else warmup,
                                 "recovery_tick":None if root is None else warmup+fault_ticks})
                for service in SERVICES:
                    control(service,"none")
                    snapshot(service)
                for tick in range(warmup+fault_ticks+recovery):
                    if root and tick==warmup:
                        control(root,kind)
                    if root and tick==warmup+fault_ticks:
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
                p.kill()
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
    args=vars(parser.parse_args())
    command=args.pop("command")
    if command=="serve":
        serve(**args)
    else:
        collect(**args)

if __name__=="__main__":
    main()
