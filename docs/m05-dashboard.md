# M05b — Live console

## Verified M05a replay (owner's reported local run)
14 batches; first high score at batch 5; first alert at batch 7; cache candidate score 0.991484648; detector score 0.994121060; cache latency ratio 34.1158, authentication 14.4712, gateway 4.3924. Scores are uncalibrated. This was replay, not fresh live capture.

## Run the live product

Requirements: existing trained local M03 model, Python virtual environment with requirements-api.txt, Node.js 20.9+ (prefer a supported LTS), npm.

Terminal 1 (repository root):
```bash
source .venv/bin/activate
python -m uvicorn sentinel.api:app --host 127.0.0.1 --port 8000
```

Terminal 2 (repository root):
```bash
cd frontend
npm install
npm run dev
```

Open http://127.0.0.1:3000.

Terminal 3 (repository root):
```bash
source .venv/bin/activate
python -m sentinel.live_demo
```

The demo starts six actual local HTTP service processes, injects a healthy, delay and error experiment, and submits each measured batch to the API before collecting the next one. Ground-truth labels are only in the experiment manifest, not transmitted to inference. The browser polls approximately once per second and follows the newest session automatically. Choose a prior session from the dropdown to inspect recorded alerts. The incident rank table shows evidence at first alert; service telemetry shows the latest batch. Root candidates remain latched; this is not automatic recovery detection.

Optional: `python -m sentinel.live_demo --seed 42 --delay 1`. To avoid occupied service ports use `--base-port 18800`. Demo uses a fresh output directory under artifacts/live_demo by default. The API has 32 in-memory sessions; restart it to clear state. No public deployment, authentication, database persistence, OpenTelemetry spans, continuous fault lifecycle or forecasting yet. Do not expose ports externally.

Build check: from frontend, run `npm run build`. Python tests: from repository root, run `python -m unittest discover -s tests -v`. Commit the npm lockfile after local install for reproducibility if desired. The assistant has committed code but has not executed the new frontend build or live integration against the owner's local artifacts.
