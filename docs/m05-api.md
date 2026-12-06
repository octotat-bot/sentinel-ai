# M05a — FastAPI inference

The default model is the graph-feature Random Forest, selected because it tied the GNN on both measured evaluations with a simpler runtime. This is a local prototype. Use the trained M03 model at artifacts/live_ml/models.joblib. Do not load untrusted joblib files.

```bash
python -m pip install -r requirements-api.txt
python -m unittest discover -s tests -v
python -m uvicorn sentinel.api:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000/docs. In a second terminal with the same venv:

```bash
python -m sentinel.replay --data artifacts/live_holdout --episode 1
```

The client sends metrics only, one complete batch at a time, without the incident manifest or fault labels. The API requires three observed healthy calibration batches (as in the current trained model), contiguous ticks, and exactly one metric per service. It applies the frozen detector threshold/persistence and returns root ranking and measured evidence. Scores are not calibrated confidence. The first alert is latched; a later low score does not establish recovery.

GET /health and /topology; POST /sessions; POST /sessions/{id}/telemetry; GET and DELETE /sessions/{id}. The response includes history and the first alert. Session memory is capped at 32 sessions and 300 ticks per session; delete sessions or restart the server to clear memory. Inference recomputes causal features over bounded history for simplicity.

The current replay is sequential ingestion of recorded data, not a live collector connection. Sessions are in-memory, local only, single worker, no auth, no durable store or multi-incident lifecycle. Do not expose this API to untrusted networks. Next milestone: live collector integration and Next.js dashboard. The assistant committed the code and tests but did not execute them against the user's local model; verify locally.
