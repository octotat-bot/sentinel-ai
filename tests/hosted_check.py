"""Exercise the production image against disposable PostgreSQL and enforced Linux limits."""
from contextlib import ExitStack
from functools import partial
from hashlib import sha256
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import subprocess
from threading import Thread
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
API = "http://127.0.0.1:8100"
SITE = "http://127.0.0.1:3100"


def docker(*args, env=None):
    return subprocess.check_output(["docker", *args], text=True, env=env).strip()


def call(path, key=None, method="GET", data=None, expected=200, headers=None):
    headers = dict(headers or {})
    if key:
        headers["Authorization"] = "Bearer " + key
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = Request(API + path, json.dumps(data).encode() if data is not None else None, headers, method=method)
    try:
        response = urlopen(req, timeout=20)
    except HTTPError as exc:
        response = exc
    with response:
        assert response.status == expected, (method, path, response.status, expected)
        return json.load(response) if "application/json" in response.headers.get("Content-Type","") else None


def ready():
    start = time.monotonic()
    while time.monotonic() - start < 180:
        try:
            if call("/health")["mode"] == "hosted-live":
                return round(time.monotonic() - start, 1)
        except (AssertionError, OSError, URLError):
            time.sleep(1)
    raise RuntimeError("Cold startup timed out")


def experiment(app, key, other, fault):
    cpu = lambda: int(dict(line.split() for line in docker("exec", app, "cat", "/sys/fs/cgroup/cpu.stat").splitlines())["usage_usec"])
    start, before = time.monotonic(), cpu()
    scenario = {"service":"cache", "fault":fault}
    run = call("/lab", key, "POST", scenario, 202)
    path = "/sessions/" + run["session_id"]
    call("/lab", other, "POST", scenario, 409)
    assert call("/lab", other) == {"status":"busy"}
    assert call("/sessions", other)["sessions"] == []
    call(path, other, expected=404)
    call(path + "/forecast", other, expected=404)
    call(path + "/review", other, "PUT", {"note":"", "revision":0,"status":"resolved"}, 404)
    call(path, other, "DELETE", expected=404)
    call(path, key, "DELETE", expected=409)
    saw_services = False
    ports = {f"0100007F:{port:04X}" for port in range(18700,18706)}
    while time.monotonic() - start < 260:
        status = call("/lab", key)
        if status["status"] != "running":
            break
        if not saw_services and status["batches"] >= 1:
            tcp = docker("exec", app, "cat", "/proc/net/tcp")
            listening = {row.split()[1] for row in tcp.splitlines()[1:] if row.split()[3] == "0A"}
            assert ports <= listening
            saw_services = True
        time.sleep(2)
    assert status["status"] == "complete" and saw_services, status
    view = call(path, key)
    rows = view["timeline"]
    assert view["archived"] and [row["tick"] for row in rows] == list(range(14))
    assert all(len(row["services"]) == 6 for row in rows)
    assert all(row["detector_score"] is not None for row in rows[5:])
    forecast = call(path + "/forecast", key)
    assert forecast["tick"] == 13 and forecast["horizon_batches"] == 2
    errors = sum(s["error_count"] for row in rows for s in row["services"])
    requests = sum(s["request_count"] for row in rows for s in row["services"])
    assert requests >= 56 and (errors > 0 if fault == "error" else errors == 0)
    if view["incident"]:
        review = {"status":"investigating", "note":"Observed during the live run.", "revision":0}
        call(path + "/review", key, "PUT", review)
        call(path + "/review", key, "PUT", review, 409)
    print(json.dumps(dict(fault=fault, seconds=round(time.monotonic()-start,1), requests=requests,
                          http_errors=errors, cpu_seconds=round((cpu()-before)/1e6,2),
                          outcome=view["experiment"]["outcome"])), flush=True)
    return path


def main():
    suffix = secrets.token_hex(5)
    pg, app = "sentinel-check-pg-"+suffix, "sentinel-check-api-"+suffix
    accounts = {name:secrets.token_urlsafe(32) for name in ("alice","bob")}
    password = secrets.token_urlsafe(32)
    env = {**os.environ, "POSTGRES_PASSWORD":password,
           "DATABASE_URL":f"postgresql://postgres:{password}@127.0.0.1/postgres",
           "SENTINEL_OPERATOR_HASHES":json.dumps({k:sha256(v.encode()).hexdigest() for k,v in accounts.items()})}
    with ExitStack() as stack:
        docker("run","-d","--name",pg,"-p","127.0.0.1:8100:10000","-e","POSTGRES_PASSWORD","postgres:17-alpine", env=env)
        stack.callback(docker,"rm","-fv",pg)
        docker("run","-d","--name",app,"--network","container:"+pg,"--cpus","0.1","--memory","512000000",
               "--memory-swap","512000000","--pids-limit","96","--cap-drop","ALL","--security-opt","no-new-privileges",
               "-e","DATABASE_URL","-e","SENTINEL_OPERATOR_HASHES","-e","SENTINEL_PUBLIC_HOST=127.0.0.1",
               "-e","SENTINEL_FRONTEND_ORIGIN="+SITE,"sentinel-live-check:local",env=env)
        stack.callback(docker,"rm","-fv",app)
        try:
            print("Cold ready seconds:", ready(), flush=True)
            cgroup = lambda name: docker("exec",app,"cat","/sys/fs/cgroup/"+name)
            assert 511990000 < int(cgroup("memory.max")) <= 512000000
            assert cgroup("memory.swap.max") == "0"
            quota, period = map(int,cgroup("cpu.max").split())
            assert quota/period == 0.1
            alice,bob = accounts.values()
            call("/sessions", expected=401)
            call("/lab", alice, headers={"Origin":"https://invalid.example"}, expected=403)
            call("/health", headers={"Host":"invalid.example"}, expected=400)
            call("/fault", alice, "POST", {}, 404)
            call("/lab", alice, "POST", {"service":"external","fault":"error"},422)
            call("/lab", alice, "POST", {"large":"x"*16500},413)
            error = experiment(app,alice,bob,"error")
            healthy = experiment(app,alice,bob,"none")
            assert error != healthy
            before = call(error,alice)
            peak = int(cgroup("memory.peak"))
            assert peak < 512000000 and "oom_kill 0" in cgroup("memory.events")
            print("Container peak bytes:",peak, flush=True)
            docker("restart",app)
            ready()
            assert call(error,alice) == before
            assert len(call("/sessions",alice)["sessions"]) == 2
            call(healthy,alice,"DELETE")
            call(healthy,alice,expected=404)
            for _ in range(60):
                call("/identity",expected=401)
            call("/identity",expected=429)
            site = ThreadingHTTPServer(("127.0.0.1",3100), partial(SimpleHTTPRequestHandler,directory=ROOT/"frontend/out"))
            stack.callback(site.server_close)
            Thread(target=site.serve_forever, daemon=True).start()
            stack.callback(site.shutdown)
            subprocess.run(["node","e2e/hosted.mjs"], cwd=ROOT/"frontend", check=True, timeout=300,
                           env={**os.environ,"E2E_OPERATOR_KEY":alice})
            browser_peak = int(cgroup("memory.peak"))
            assert browser_peak < 512000000 and "oom_kill 0" in cgroup("memory.events")
            print("Peak including post-restart browser run:", max(peak, browser_peak), flush=True)
            docker("exec",pg,"createdb","-U","postgres","sentinel_contract")
            with (ROOT/"tests/hosted_store_contract.py").open() as contract:
                subprocess.run(["docker","run","--rm","-i","--network","container:"+pg,"-e","DATABASE_URL",
                                "sentinel-live-check:local","python","-"],stdin=contract,env=env,check=True,timeout=120)
        except BaseException:
            subprocess.run(["docker","logs","--tail","100",app])
            raise


if __name__ == "__main__":
    main()
