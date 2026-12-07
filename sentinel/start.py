"""Start the local SENTINEL application with one command; no retraining."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent.parent
API = "http://127.0.0.1:8000"
UI = "http://127.0.0.1:3000"


def preflight(root=ROOT, env=None):
    env = os.environ if env is None else env
    problems = []
    model = Path(env.get("SENTINEL_MODEL_PATH", "artifacts/live_ml/models.joblib"))
    if not (root / model).is_file():
        problems.append("Missing diagnosis model: " + str(model) + ". Train only if it does not already exist.")
    if not (root / "frontend/node_modules/next").is_dir():
        problems.append("Frontend dependencies missing: cd frontend && npm ci")
    for name in ("fastapi", "uvicorn", "joblib", "pandas", "sklearn"):
        if importlib.util.find_spec(name) is None:
            problems.append("Missing Python package " + name + ": python -m pip install --require-hashes -r requirements-api.lock")
    if not shutil.which("npm") or not shutil.which("node"):
        problems.append("Node.js and npm are required.")
    else:
        try:
            version=subprocess.check_output(["node","--version"],text=True,timeout=5).strip()
            parts=tuple(int(x) for x in version.lstrip("v").split(".")[:2])
            if parts < (20,9):
                problems.append("Node.js 20.9+ is required.")
        except (OSError,ValueError,subprocess.SubprocessError):
            problems.append("Could not check Node.js version.")
    for port in (8000,3000):
        try:
            with socket.socket() as sock:
                sock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
                sock.bind(("127.0.0.1",port))
        except OSError:
            problems.append(f"Port {port} unavailable; stop the existing server yourself.")
    return problems


def ready(process, url, stopping, timeout=60):
    deadline=time.monotonic()+timeout
    while not stopping() and time.monotonic()<deadline:
        if process.poll() is not None:
            raise RuntimeError(f"Server exited with code {process.returncode}: {url}")
        try:
            with urlopen(url,timeout=1) as response:
                if response.status==200:
                    return
        except OSError:
            pass
        time.sleep(.25)
    raise RuntimeError("Startup interrupted or server not ready: "+url)


def stop_process(process, graceful=False):
    """Signal only processes launched by this invocation; POSIX group cleanup."""
    if process.poll() is None:
        try:
            if graceful:
                process.send_signal(signal.SIGINT)
            else:
                os.killpg(process.pid,signal.SIGTERM)
            process.wait(timeout=20 if graceful else 5)
        except (ProcessLookupError,subprocess.TimeoutExpired):
            pass
    # The session may still contain descendants after the parent has exited.
    try:
        os.killpg(process.pid,signal.SIGTERM)
    except ProcessLookupError:
        pass
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid,signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check",action="store_true",help="check prerequisites without starting servers")
    p.add_argument("--no-forecast",action="store_true",help="disable optional research forecast")
    args=p.parse_args()
    if os.name!="posix":
        p.error("This launcher supports macOS and Linux; use README commands elsewhere.")
    errors=preflight()
    if errors:
        for error in errors:
            print("ERROR:",error,file=sys.stderr)
        return 1
    print("Prerequisite checks passed.",flush=True)
    if args.check:
        return 0
    env=os.environ.copy()
    env["SENTINEL_ENABLE_LAB"]="1"
    forecast=Path(env.get("SENTINEL_FORECAST_PATH","artifacts/forecast_ml/model.joblib"))
    if not args.no_forecast and (ROOT/forecast).is_file():
        env["SENTINEL_FORECAST_PATH"]=str(forecast.resolve() if forecast.is_absolute() else ROOT/forecast)
    else:
        env.pop("SENTINEL_FORECAST_PATH",None)
    env["NEXT_PUBLIC_SENTINEL_API"]=API
    env["UVICORN_WORKERS"]="1"
    stopping=False
    def request_stop(*_):
        nonlocal stopping
        stopping=True
    signal.signal(signal.SIGINT,request_stop)
    signal.signal(signal.SIGTERM,request_stop)
    backend=frontend=None
    try:
        backend=subprocess.Popen([sys.executable,"-m","uvicorn","sentinel.api:app",
              "--host","127.0.0.1","--port","8000","--workers","1","--no-proxy-headers"],cwd=ROOT,env=env,start_new_session=True)
        ready(backend,API+"/health",lambda:stopping)
        frontend=subprocess.Popen(["npm","run","dev"],cwd=ROOT/"frontend",env=env,start_new_session=True)
        ready(frontend,UI,lambda:stopping,timeout=120)
        print("\nSENTINEL ready: "+UI+"\nAPI docs: "+API+"/docs\nPress Ctrl+C to stop both servers.",flush=True)
        while not stopping:
            if backend.poll() is not None or frontend.poll() is not None:
                raise RuntimeError("A server exited unexpectedly.")
            time.sleep(.3)
        return 0
    except (RuntimeError,OSError) as exc:
        if stopping:
            return 0
        print("ERROR:",exc,file=sys.stderr)
        return 1
    finally:
        if frontend is not None:
            stop_process(frontend)
        if backend is not None:
            stop_process(backend,graceful=True)


if __name__=="__main__":
    raise SystemExit(main())
