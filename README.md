# SENTINEL

Dependency-aware incident intelligence | Milestone 01

A reproducible AI/ML research prototype for detecting abnormal service behavior and ranking likely root causes in a distributed application. This milestone uses synthetic telemetry, not production telemetry or real running microservices. No paid APIs or GPU required.

## Quick start (macOS)

Requires Python 3.10–3.12 recommended and a terminal. From the project directory:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m sentinel --episodes 240 --seed 42
```

The final command generates a labelled dataset, trains both models, and evaluates on held-out episodes. Generated files are excluded from Git.

| Output | Description |
|---|---|
| `artifacts/telemetry.csv` | Synthetic service-level time series and ground truth |
| `artifacts/models.joblib` | Trained Isolation Forest and Random Forest plus threshold |
| `artifacts/evaluation.json` | Held-out metrics and episode-level diagnostics |
| `artifacts/splits.json` | Reproducible episode membership |

Only load joblib files you generated or trust; serialized models can execute code on loading.

## Research design

Six connected services produce CPU, memory, latency and error-rate measurements. Four fault signatures propagate from failed dependencies to upstream callers with variable lag, severity and background load. Healthy episodes are included. The graph is fixed for this milestone.

1. Generate telemetry with known incident root labels.
2. Build causal rolling-window features relative to the initial healthy calibration period. Include dependency and caller features.
3. Partition complete episodes into training, validation and test sets (70/15/15); no windows from a held-out episode enter training.
4. Fit Isolation Forest on unaffected training windows. Choose its score threshold on validation data only.
5. Fit a Random Forest root-cause ranker on labelled training windows. Compare it against a simple largest-shift baseline.
6. Evaluate service-window detection and incident ranking, report false alerts and detection delays.

## Example run

See [`docs/example-evaluation.json`](docs/example-evaluation.json) for the actual seed-42 reference run on 240 synthetic episodes. Your results may differ with package versions. The ranker is evaluated at the first alert **after known onset** (a retrospective evaluation), and at a fixed horizon after onset. Neither metric should be presented as fully online production accuracy. Healthy-episode alerts and early alerts are reported separately. The strong ranking scores reflect this simplified simulator, not validated real-world generalization.

## Project layout

```text
sentinel/
  simulate.py       # fault injection in a numerical simulator
  features.py       # rolling telemetry and graph-neighbor features
  pipeline.py       # training, validation, evaluation, persistence
  __main__.py       # command-line entry point
tests/              # reproducibility, split isolation, feature causality, graph and label tests
docs/               # reference results and research plan
```

## Next milestones

- M02: integrate public RCAEval telemetry with a separate data adapter; compare on actual labelled benchmark incidents and test domain shift.
- M03: instrument real containerized microservices with OpenTelemetry, collect independent faults, and evaluate streaming alerts including false alarms.
- M04: compare graph-aware ranking against non-graph baselines; add a GNN only if justified by the data and experiments.
- M05: FastAPI inference and Next.js incident dashboard; live fault demonstration.
- M06: evaluate forecasting as a separate research extension, document limitations and reproduce results.

## Owner's first task

Run the quick-start commands. Open the evaluation JSON. Explain why episode-level splits matter, why validation sets thresholds, and why a high synthetic accuracy is not evidence of production reliability. Share the results before moving on to real telemetry.
