"""Drive Chromium against an owned API, production UI, and disposable history."""
import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sentinel.replay import batches, request
from sentinel.start import API, UI, ready, stop_process


@contextmanager
def server(command, directory, env, url):
    process = subprocess.Popen(command, cwd=directory, env=env, start_new_session=True)
    try:
        ready(process, url, lambda: False)
        yield
    finally:
        stop_process(process, graceful=True)


def run(fixture):
    # Never reuse an existing app. The browser edits only sessions from this run.
    for port in (3000, 8000):
        with socket.socket() as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("127.0.0.1", port))
    with TemporaryDirectory(prefix="sentinel-browser-") as tmp:
        work = Path(tmp)
        model = ROOT / "artifacts/live_ml/models.joblib"
        if fixture:
            import joblib
            from test_api import batch, bundle
            model = work / "fixture.joblib"
            joblib.dump(bundle(), model)
            samples = [batch(t, t >= 3) for t in range(6)]
        else:
            samples = list(batches(ROOT / "artifacts/live_holdout", 1))
        env = {**os.environ, "SENTINEL_MODEL_PATH": str(model),
               "SENTINEL_DB_PATH": str(work / "history.sqlite3"),
               "SENTINEL_ENABLE_LAB": "1", "NEXT_TELEMETRY_DISABLED": "1",
               "PYTHONPATH": os.pathsep.join(map(str, [ROOT, ROOT / "tests"]))}
        env.pop("SENTINEL_FORECAST_PATH", None)
        forecast = ROOT / "artifacts/forecast_ml/model.joblib"
        if not fixture and forecast.is_file():
            env["SENTINEL_FORECAST_PATH"] = str(forecast)
        frontend = ROOT / "frontend"
        backend = [sys.executable, "-m", "uvicorn", "sentinel.api:app", "--host",
                   "127.0.0.1", "--port", "8000", "--workers", "1", "--no-proxy-headers", "--no-access-log"]
        console = ["node", "node_modules/next/dist/bin/next", "start", "--hostname", "127.0.0.1"]
        with server(console, frontend, env, UI):
            for phase in ("live", "archive"):
                with server(backend, work, env, API + "/health"):
                    if phase == "live":
                        sid = request(API, "/sessions", {})["session_id"]
                        for sample in samples:
                            request(API, f"/sessions/{sid}/telemetry", sample)
                    subprocess.run(["node", "e2e/workflow.mjs", phase, sid], cwd=frontend,
                                   env=env, check=True, timeout=120)
        print("Browser workflow passed using " + ("fixture inference." if fixture else "the saved diagnosis model."))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", action="store_true", help="Use a labeled test double for CI without local research artifacts.")
    run(parser.parse_args().fixture)
