# M09 engineering handoff

For current verification, locks and incident management, see the [engineering guide](engineering.md) and [progress record](../PROGRESS.md).

The M07 research UI and interactive cache-latency demo were visually verified by the owner. M08 SQLite persistence was committed but no owner restart result has been received. This milestone adds a repeatable check instead of assuming it passes.

## Local checks (existing project root)

    source .venv/bin/activate
    python -m unittest discover -s tests -v
    python -m sentinel.verify
    python -m sentinel.start --check
    python -m sentinel.start

Stop old frontend/backend processes before starting the launcher. No retraining or changes to existing artifacts are required. The verification uses actual saved model and telemetry files and temporary storage, not the application database. If the default capture or model is unavailable, use explicit --data and --model flags. The verifier reports whether an incident was recorded but does not require a correct diagnosis to pass a storage integration check.

## Changes

- Single-command POSIX local startup with readiness, port and dependency checks.
- Explicit shutdown of owned process groups and graceful backend shutdown attempt.
- Shared label-free replay batch reader.
- Temporary-database verification of actual inference, exact restoration, write rejection and deletion persistence.
- API rejects untrusted Host and mutating browser Origin headers. This is local-only defense in depth, not authentication; keep all services bound to loopback.
- GitHub Actions workflow: Python tests with CPU PyTorch, six-service real HTTP smoke capture, frontend production build.

## Risks recorded at the M09 handoff

The assistant did not have the full Mac checkout or locally trained model files in this chat. The new code was committed through GitHub; actual local tests and browser startup remain to be verified. Check Actions for CI status; no successful workflow is claimed before a completed run. Frontend dependency resolution uses npm install when there is no committed lockfile. Capture timing and package versions can affect reproducibility. Existing SQLite history is bounded to 32 sessions and 300 ticks per session; restored sessions are read-only. The current control plane has no authentication or persistent lab verdicts. Model scores remain uncalibrated; forecasting is research-only. No new ML performance claim is made in this milestone.
