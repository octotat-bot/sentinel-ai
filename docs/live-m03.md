# M03a — Local HTTP telemetry collection

Run from the repository root with Python 3.10+:

```bash
python -m unittest discover -s tests -v
python -m sentinel.live collect --episodes 3 --requests 2 --warmup 3 --fault-ticks 3 --recovery 2
```

This smoke run starts six separate Python processes on loopback ports 18700–18705, sends HTTP requests through the gateway, injects delay and HTTP 503 failures into dependencies, and shuts down its own processes. It refuses to run if the ports cannot be bound. If a port is busy, choose another free range using `--base-port 18800`.

Expected shape: 3 episodes × 8 ticks × 6 services = 144 telemetry rows; one healthy episode and two faulty episodes. Measured request counts, errors and latencies depend on execution. Some services may receive no traffic during upstream failures; missing latencies are blank, not zero.

For a larger capture after the smoke test:

```bash
python -m sentinel.live collect --episodes 12 --out artifacts/live_full
```

Outputs:
- `artifacts/live/telemetry.csv`: measured per-service HTTP request counts, errors, mean and p95 handler latency per workload batch.
- `artifacts/live/incidents.json`: separate injection labels and episode boundaries; never use as inference features.
- `artifacts/live/capture.json`: capture summary.

Limitations: these are deliberately small HTTP services with simulated business logic and real network requests; the database and cache are service stand-ins. This is not a production deployment, actual database failure, CPU/memory instrumentation, OpenTelemetry tracing, or an ML evaluation. Batches are workload-driven, not equally spaced wall-clock samples. The prior synthetic and RCAEval models use different features and are not directly compatible. M03b will introduce an adapter and incident-disjoint model evaluation after capture validation; standard telemetry instrumentation comes later.

Local-only fault controls must never be exposed to untrusted networks.
