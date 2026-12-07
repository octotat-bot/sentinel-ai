"""Exercise the static Vercel output with the real read-only API and packaged models."""
import os
import subprocess
import sys
from browser_e2e import ROOT, server

if __name__ == "__main__":
    env = {**os.environ, "SENTINEL_PUBLIC_HOST":"127.0.0.1",
           "SENTINEL_FRONTEND_ORIGIN":"http://127.0.0.1:3100", "OPENBLAS_NUM_THREADS":"1",
           "OMP_NUM_THREADS":"1", "MKL_NUM_THREADS":"1"}
    frontend = ROOT / "frontend"
    api = [sys.executable, "-m", "uvicorn", "sentinel.public:app_factory", "--factory",
           "--host", "127.0.0.1", "--port", "8100", "--no-access-log"]
    files = [sys.executable, "-m", "http.server", "3100", "--bind", "127.0.0.1",
             "--directory", str(frontend / "out")]
    with server(api, ROOT, env, "http://127.0.0.1:8100/health"), server(files, ROOT, env, "http://127.0.0.1:3100"):
        subprocess.run(["node", "e2e/portfolio.mjs"], cwd=frontend, env=env, check=True, timeout=100)
