# SENTINEL

**Dependency-aware incident detection and root-cause intelligence.**

An AI/ML engineering project that measures HTTP service telemetry, detects incidents from causal features, ranks root-cause candidates using a service dependency graph, and presents evidence in an interactive dashboard.

## Results

| Evaluation | Result |
|---|---|
| Synthetic telemetry (240 episodes) | Detection F1 89.40%; synthetic-only baseline |
| RCAEval RE1-OB (125 recorded benchmark cases) | Retrospective Top-1 88% vs 80% largest-shift baseline; 25 test cases |
| Local HTTP experiment (90 episodes) | Event F1 95.65%; graph-aware RF Top-1 11/12 end-to-end |
| Independent capture (45 episodes, +50% requests per batch) | Event F1 98.31%; 29/30 incidents detected; 0/15 healthy episodes alerted |
| Independent root ranking | Graph-feature RF and directed GNN both 29/30 end-to-end; 29/29 conditional on detection |
| Forecast research (64 episodes) | Test precision 40%, recall 35.29%, 4/9 measurable breach onsets warned; not reliable for operational alerts |

The reported local results were supplied by the project owner. These are controlled fixed-topology experiments, not production reliability guarantees. Known healthy calibration, two tested diagnosis fault types, small samples and uncalibrated scores limit generalization. The RCAEval model uses known onset; the local diagnosis model does not. See the detailed reports in [docs](docs).

## Architecture

```mermaid
flowchart LR
 A[Six local HTTP services] --> B[Measured batch telemetry]
 B --> C[Causal feature extraction]
 C --> D[RF incident detector]
 C --> E[Graph-feature RF ranker]
 D --> F[First-alert policy]
 E --> F
 F --> G[FastAPI session API]
 G --> H[Next.js dashboard]
 B -. optional .-> I[Experimental latency forecast]
 I -. research scores only .-> H
```

The directed GNN and node-only MLP are research alternatives. The default graph-feature RF tied the GNN in the measured evaluations with a simpler runtime. The database and cache services are lightweight HTTP stand-ins, not actual database products. There is no deployed OpenTelemetry collector or production authentication. SQLite retains the original telemetry, first-alert evidence, lab outcome and analyst review. After restart, analysts can update reviews while the measurements remain frozen.

## Quick start

The verified environment uses CPython 3.13 and Node 22. The API and dashboard run on a single machine. On an existing checkout with a working environment and trained models, go straight to the launcher.

For a fresh checkout, create the environment and install the locked runtime dependencies.

```bash
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install --require-hashes -r requirements-api.lock
(cd frontend && npm ci)
```

The launcher expects a trusted local diagnosis bundle at `artifacts/live_ml/models.joblib`. For an empty checkout only, the following commands create the initial capture and bundle. Existing research workspaces should use their saved artifacts.

```bash
python -m sentinel.live collect --episodes 90 --out artifacts/live_full
python -m sentinel.live_ml --data artifacts/live_full --out artifacts/live_ml
```

### One-command local startup

After the dependencies and model artifact exist, run this from the repository root:

```bash
source .venv/bin/activate
python -m sentinel.start
```

Open http://127.0.0.1:3000. The launcher enables the local experiment lab, loads the optional forecast artifact if present, starts both servers on loopback and stops its own processes on Ctrl+C. It never retrains models, installs packages, or kills an existing server. Use `python -m sentinel.start --check` for prerequisite checks, or `--no-forecast` to disable forecasting. macOS/Linux supported.

### Verification

```bash
python -m unittest discover -s tests -v
python -m sentinel.verify
```

The second command replays recorded telemetry using the existing trained model, verifies exact history restoration and read-only archives, and checks persistent deletion using a temporary SQLite database. It does not modify the main incident database or constitute a new benchmark. Requires the existing live_holdout capture; use `--data` to select another recorded capture.

For the full suite, including the neural comparison, use the platform research lock. The browser check exercises the production UI, real local services and a backend restart with disposable storage. CI uses a test double for model inference because trained bundles stay local. See the [engineering guide](docs/engineering.md) for installation and validation on both platforms.

```bash
(cd frontend && npm run build && npx playwright install chromium)
python tests/browser_e2e.py
```

The [research and viva guide](docs/research-report.md) covers the protocol, denominators, limitations and interview questions. [PROGRESS.md](PROGRESS.md) records the verification results.

### Manual startup (alternative)

Terminal 1, repository root:
```bash
source .venv/bin/activate
python -m uvicorn sentinel.api:app --host 127.0.0.1 --port 8000
```

Terminal 2, repository root:
```bash
cd frontend
npm ci
npm run dev
```

Open http://127.0.0.1:3000. API docs: http://127.0.0.1:8000/docs. The Research navigation opens recorded model comparisons at /research; the incident evidence panel compares the first alert against calibration measurements. To run an experiment from the browser without Terminal 3, restart the backend with SENTINEL_ENABLE_LAB=1 as described in [interactive lab instructions](docs/m07-lab.md).

Terminal 3, repository root:
```bash
source .venv/bin/activate
python -m sentinel.live_demo
```

The demo creates separate healthy, delay and HTTP error sessions, streams unlabeled measurements to inference, and shuts down its own local service processes. Select a session to inspect its first alert. All servers must remain local-only. Do not expose fault controls or the API to untrusted networks.

## Reproduce research

| Experiment | Protocol |
|---|---|
| Synthetic baseline | [Research plan](docs/research-plan.md) and [reference metrics](docs/example-evaluation.json) |
| RCAEval | [Benchmark results](docs/rcaeval-m02-results.json); use the research lock and the recorded dataset revision in the [research guide](docs/research-report.md) |
| Local telemetry | [Capture](docs/live-m03.md), [causal training](docs/live-m03b.md) |
| Neural comparison | [GNN protocol](docs/m04-gnn.md), [exploratory results](docs/m04-exploratory-results.json), [independent holdout](docs/m04-holdout-results.json) |
| Application | [API](docs/m05-api.md), [dashboard](docs/m05-dashboard.md), [interactive lab](docs/m07-lab.md), [persistent history](docs/m08-history.md) |
| Forecast research | [Protocol](docs/m06-forecast.md), [results](docs/m06-forecast-results.json), [optional integration](docs/m06-integration.md) |

## Project layout

```text
sentinel/
  simulate.py           numerical simulator
  pipeline.py           synthetic ML baseline
  benchmark.py          RCAEval retrospective ranking
  live.py               measured HTTP experiments
  live_ml.py            detector and graph-feature ranker
  gnn.py                directed neural ranking and ablation
  api.py                local inference sessions
  replay.py             recorded telemetry streaming
  live_demo.py          live collector integration
  forecast.py           experimental latency prediction
  forecast_inference.py optional research scoring
frontend/               Next.js monitoring console
tests/                  automated tests
docs/                   methods, results and limitations
artifacts/              generated locally, excluded from Git
```

## Scope and future work

This prototype records a single first-alert incident per session. Scores are not calibrated confidence; incident records are not proof of causal diagnosis or recovery. Forecast scores are disabled by default and never trigger operational alerts. Future research requires fresh independent captures, unseen topologies and additional fault families. The current operating scope is a trusted local machine. Preserve negative results and keep observed test sets out of tuning.

## Hosted live lab

The Vercel console starts fresh experiments on six private HTTP services in one Render Docker instance. Each operator has a private PostgreSQL incident history on Neon. The original trained models score each new batch. Visitors can explore the full research dashboard without an operator key. The local launcher runs the same experiment and inference engine with SQLite. [Manual deployment and resource verification](docs/portfolio.md)
