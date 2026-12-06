# M06a — Predict future latency degradation

M05b frontend was observed connected and displaying the API gateway candidate, detector timeline, six-service topology and live request measurements in screenshots supplied by the project owner. This is an end-to-end local demo, not production monitoring.

## Experiment
The existing diagnosis model remains unchanged. Collect a new dataset of 64 controlled episodes with healthy, gradual ramp, transient pulse and abrupt delay profiles. Delay magnitudes and intervention starts vary. Real HTTP request durations are measured. The model sees only observed current/past telemetry, not intervention times, schedules, labels, service identities or episode IDs as numeric model features. It uses gateway-specific and aggregated service/graph features.

```bash
python -m unittest discover -s tests -v
python -m sentinel.live collect --forecast-profiles --episodes 64 --warmup 5 --fault-ticks 12 --recovery 3 --seed 2026 --out artifacts/forecast_data
python -m sentinel.forecast
```

64 × 20 × 6 = 7,680 telemetry rows. The collector uses the original delay setting by default outside forecast mode. Each profile has 16 episodes. The forecast model uses the first three batches for healthy calibration, sets an experimental gateway latency limit to the greater of 2x median baseline and baseline +20ms, and forecasts a new threshold crossing within the next two completed workload batches, only when current latency is below the limit. Last two batches are excluded because future outcomes are incomplete. Abrupt faults are intentionally included as a difficult negative control: not all are predictable.

Split complete episodes into 60/20/20 train/validation/test, stratified by intervention profile. A supervised Random Forest is compared to persistence, linear trend and a validation-tuned near-threshold heuristic. The model warning threshold is selected using validation F1; test metrics report batch-level precision/recall/F1, average precision, false warnings, and breach-onset recall/lead time. Multiple windows per episode are correlated. Persistence cannot warn before breach by definition and is a trivial lower bound; trend and near-threshold are stronger controls. This is forecasting a latency breach, not arbitrary outage prediction or a claim of forecasting causal cascades. Do not tune on the test results.

Outputs: artifacts/forecast_ml/evaluation.json, model.joblib, splits.json, test_predictions.csv. Local trusted artifacts only. Forecast is not yet connected to the dashboard; evaluate it first. The assistant committed this code but did not execute it in the owner's environment.
