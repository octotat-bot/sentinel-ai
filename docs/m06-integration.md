# Forecast research panel

The primary detector and RCA policy are unchanged. Forecasting is disabled by default, and even when enabled it cannot create incidents. The forecast endpoint reads the session's observed history only. It requires the locally trained trusted artifact and reports a score only when the gateway is below the experimental latency limit. An already-breached limit is not a forecast.

Stop the backend and run from the project root:
```bash
source .venv/bin/activate
python -m unittest discover -s tests -v
SENTINEL_FORECAST_PATH=artifacts/forecast_ml/model.joblib python -m uvicorn sentinel.api:app --host 127.0.0.1 --port 8000
```

Run the frontend as before. In a separate terminal:
```bash
source .venv/bin/activate
python -m sentinel.replay --data artifacts/forecast_data --episode 1 --delay 1
```

Episode 1 uses a ramp intervention, but there is no guarantee that a warning will occur or be correct. This is a replay of measured telemetry from the forecast experiment; it is not a new validation test. The dashboard panel displays the current score, experimental latency limit and research-only status. It handles disabled, unavailable, calibration and already-breached states. The forecast RF test precision was 40%, recall 35.29%, and 9 of 15 warning batches were false warnings. The near-threshold heuristic had better validation F1. See m06-forecast-results.json. Do not market this feature as reliable predictive outage detection.

New integration is committed but not execution-tested against the owner's artifacts. Run all tests and verify the browser. Normal diagnosis remains available with the environment variable omitted.
