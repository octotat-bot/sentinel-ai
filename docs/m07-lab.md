# M07A — Interactive local experiment control

The project owner verified the forecast panel visually: score 42.3%, gateway mean latency 38.9 ms, experimental limit 73.4 ms, below score threshold. This verifies displayed integration, not forecast accuracy.

Enable the lab explicitly on the loopback-only backend:

```bash
source .venv/bin/activate
python -m unittest discover -s tests -v
SENTINEL_ENABLE_LAB=1 SENTINEL_FORECAST_PATH=artifacts/forecast_ml/model.joblib python -m uvicorn sentinel.api:app --host 127.0.0.1 --port 8000
```

Start the frontend in a separate terminal:

```bash
cd frontend
npm run dev
```

Open http://127.0.0.1:3000. In Experiment control choose Cache and Latency injection (+120 ms), then Run experiment. No third terminal needed. Wait until the experiment finishes. Try an HTTP 503 error and healthy control as separate runs.

The API accepts only fixed service names and three predefined interventions. One run at a time, four requests per batch, 5 baseline / 6 intervention / 3 post-intervention batches; six fixed loopback ports 18700–18705. Stop other collectors first. The collector cleans up owned service processes in its finally block. The controller checks for shutdown between batches and waits for cleanup. The session receives only metrics, not fault labels. After completion, compare the latched first alert with the chosen root and known injection window. Results can be incorrect or missed. Per-run raw telemetry and labels are stored under artifacts/lab/<run_id>; session and latest lab status remain in memory. The existing session cap still applies. No public deployment or external targets. This is not an authenticated production control plane. Run the backend with a single worker and do not expose it externally.

New controller and dashboard are committed but not yet execution-tested against the owner's environment. Test locally before claiming success. A demonstration run is not independent benchmark validation.
