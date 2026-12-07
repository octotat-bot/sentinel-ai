"""Exercise the public runtime under a Linux memory cgroup, or measure peak worker RSS locally."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import resource
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
BUDGET = 512_000_000


def check(require_cgroup):
    group = Path("/sys/fs/cgroup")
    if require_cgroup:
        assert int((group / "memory.max").read_text()) <= BUDGET
        assert int((group / "memory.swap.max").read_text()) == 0
        quota, period = (group / "cpu.max").read_text().split()
        assert int(quota) / int(period) <= .1
    env = {**os.environ, "SENTINEL_PUBLIC_HOST": "127.0.0.1",
           "SENTINEL_FRONTEND_ORIGIN": "http://127.0.0.1:3100",
           "OPENBLAS_NUM_THREADS":"1", "OMP_NUM_THREADS":"1", "MKL_NUM_THREADS":"1"}
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.listen(32)
        proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "sentinel.public:app_factory",
                                 "--factory", "--fd", str(sock.fileno()), "--workers", "1",
                                 "--limit-concurrency", "16", "--backlog", "32", "--timeout-keep-alive", "3",
                                 "--no-proxy-headers", "--no-access-log"], cwd=ROOT, env=env, pass_fds=(sock.fileno(),))
    def read(path):
        with urlopen(f"http://127.0.0.1:{port}" + path, timeout=240) as response:
            return json.load(response)
    try:
        start = time.monotonic()
        assert read("/health")["status"] == "ready"
        ready_seconds = round(time.monotonic()-start, 1)
        catalog = read("/scenarios")
        paths = ["/scenarios/" + r["id"] for r in catalog] * 24
        with ThreadPoolExecutor(max_workers=8) as pool:
            for payload in pool.map(read, paths):
                assert len(payload["timeline"]) == payload["scenario"]["batch_count"]
    finally:
        proc.terminate()
        proc.wait(timeout=20)
    rss = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    rss_bytes = rss if sys.platform == "darwin" else rss * 1024
    peak = int((group / "memory.peak").read_text()) if require_cgroup else rss_bytes
    print(json.dumps(dict(ready_seconds=ready_seconds, requests=len(paths), concurrent_clients=8,
                          worker_peak_bytes=rss_bytes, budget_bytes=BUDGET,
                          cgroup_peak_bytes=peak if require_cgroup else None)), flush=True)
    assert peak < BUDGET and proc.returncode in (0, -15)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--require-cgroup", action="store_true")
    check(parser.parse_args().require_cgroup)
