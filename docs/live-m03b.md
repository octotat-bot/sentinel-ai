# M03b — Causal replay and dependency-aware ML

M03a smoke run reported by project owner: 3 episodes, 6 services, 8 ticks each, 144 rows, 300 observed HTTP requests (including downstream calls), 6 errors, 1 healthy episode, cache delay and gateway error faults. Reported locally, not independently rerun.

Collect 90 new episodes with the default 5 warm-up, 6 fault and 3 recovery ticks:

```bash
python -m sentinel.live collect --episodes 90 --out artifacts/live_full
python -m sentinel.live_ml --data artifacts/live_full
```

The collection should yield 7,560 service-tick rows, 30 healthy and 60 fault episodes. Root services are randomly chosen by the existing seeded collector, so their coverage is not guaranteed to be balanced. Timing and latency measurements vary across runs.

The ML pipeline uses 3 initial healthy batches as calibration, then constructs only current and past batch features. Root labels, onset and recovery times are not inputs. A supervised Random Forest detects active faults at the system level. Validation alone selects the alert threshold and number of consecutive positive batches. Test evaluation uses the first emitted alert, never searches for the first post-onset alert. Early or late alerts count as incorrect and missed detections. The detector is shared by a fixed heuristic, a service-only Random Forest, and a graph-feature Random Forest root ranker. End-to-end ranking counts missed/incorrect alerts as failures. Conditional ranking only evaluates correctly detected incidents. The split is 60/20/20 by complete episode, stratified by scenario type.

Outputs: artifacts/live_ml/evaluation.json, test_alerts.json, test_scores.csv, splits.json, models.joblib. Do not commit generated telemetry/models. Keep the test set untouched for model tuning.

Limitations: controlled single faults on fixed topology and simple HTTP stand-ins; known healthy calibration and batch-wise offline replay, not deployed streaming inference; no claims of unseen topology or fault type generalization. Graph features are not a GNN. The new code has not been execution-tested by the assistant; run all tests and share the evaluation report.
