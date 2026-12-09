# Deploying the live SENTINEL lab

The public research dashboard works without a login. An invited operator can start a fresh, 14-batch HTTP experiment, follow measured telemetry, inspect the detector and root ranking, and manage their own incident history. Use a personal Vercel Hobby site, one Render Free Docker web service and one Neon Free database. All three initial deployments are manual.

## 1. Neon PostgreSQL

Create a **Free** Neon project with PostgreSQL **17**. Choose a region near the Render service. Create a dedicated database `sentinel` owned by a dedicated application role. The role needs to connect and create tables in that database's default schema. Use one production branch, enable scale-to-zero and select the smallest available compute. In **Connect**, select the application role, database and **pooled connection**. Preserve the encoded username and password, use the pooler hostname and set the TLS query parameters as follows.

```text
postgresql://<role>:<encoded-password>@<pooler-host>/sentinel?sslmode=verify-full&sslrootcert=/etc/ssl/certs/ca-certificates.crt&channel_binding=require
```

Store the complete URL only in Render's secret environment. Startup creates the two application tables. The client uses short transactions, transaction-scoped locks, a maximum of three connections and automatic prepared statements disabled. The Docker image includes the CA bundle. [Neon secure connections](https://neon.com/docs/connect/connect-securely)

## 2. Operator access

Generate a separate 32-byte random key for each invited person in a private terminal or password manager. This example displays one key and its matching hash. Deliver the key privately to that operator. Store only the named hashes in Render. Keep the same operator name when rotating keys to retain that person's history.

```bash
python3 -c 'import secrets,hashlib,json; k=secrets.token_urlsafe(32); print("Operator key:", k); print("Render setting:", json.dumps({"owner": hashlib.sha256(k.encode()).hexdigest()}))'
```

Set `SENTINEL_OPERATOR_HASHES` to a single JSON object of one to 32 distinct name/digest pairs, for example `{"owner":"<64 lowercase hex digits>","reviewer":"<another SHA-256 digest>"}`. Removing or replacing a hash and manually redeploying revokes the old key. The browser keeps a signed-in key in memory and drops it on sign-out, leaving the console, page reload or 15 minutes without operator interaction. Anyone with a given key can access that operator's records. The research page contains no private session data.

## 3. Render backend

Use **New → Blueprint** and the root `render.yaml`, or **New → Web Service** with the following settings. Applying a Blueprint manually starts its initial build. Choose an available name and plan the stable Vercel production origin before starting.

| Field | Value |
|---|---|
| Branch / root directory | `main` / repository root |
| Workspace / service | Hobby / Web Service |
| Runtime / instance | Docker / **Free**, one instance |
| Build context / Dockerfile | `.` / `./Dockerfile` |
| Build | Dockerfile default, equivalent to `docker build -t sentinel-live .` |
| Docker Command | Leave empty to use the image CMD below |
| Health check | `/health` |
| Auto-deploy | Off |
| Persistent disk | None |

| Render environment | Exact value or source |
|---|---|
| `DATABASE_URL` | The verified-TLS Neon pooler URL from step 1 |
| `SENTINEL_OPERATOR_HASHES` | The private JSON setting from step 2 |
| `SENTINEL_FRONTEND_ORIGIN` | Exact production frontend origin, e.g. `https://YOUR-PROJECT.vercel.app`, with no trailing slash |
| `PORT`, `RENDER_EXTERNAL_HOSTNAME` | Render supplies both |
| `SENTINEL_PUBLIC_HOST` | Omit for the default domain. For a single custom API domain, use its exact lowercase hostname and configure Render health checks and the frontend for that domain. |

The image pins Python 3.13.6 and installs `requirements-hosted.lock` with hash verification. BLAS, OpenMP and MKL thread counts are one. The non-root start command is:

```sh
exec python -m uvicorn sentinel.hosted:app_factory --factory --host 0.0.0.0 --port "${PORT:-10000}" --workers 1 --limit-concurrency 24 --backlog 32 --timeout-keep-alive 3 --no-proxy-headers --no-access-log
```

Open the assigned HTTPS origin's `/health` after startup. Expect `"mode":"hosted-live"` and `"storage":"PostgreSQL"`. Startup checks both packaged models and initializes the database. Subsequent health probes are lightweight and let Neon sleep. [Render Blueprint settings](https://render.com/docs/blueprint-spec) · [Health check hostnames](https://render.com/docs/health-checks)

## 4. Vercel frontend

Import the repository under your personal **Hobby** scope. Use your connected personal GitHub owner account for a private repository. Set these values before the first manual deployment.

| Field | Value |
|---|---|
| Production branch / root directory | `main` / `frontend` |
| Framework preset / Node.js | **Other** / **22.x** |
| Install command | `npm ci` |
| Build command | `npm run build:hosted` |
| Output directory | `out` |
| Start command | None. Vercel serves the exported static files. |
| Production environment variable | `NEXT_PUBLIC_SENTINEL_API=https://YOUR-SERVICE.onrender.com` with the actual HTTPS API origin and no trailing slash |
| Production deployment protection | Public site. The live API authenticates each operator. |

The frontend build selects live mode and bundles the public API origin. Keep credentials in Render. Rebuild the frontend manually if its API origin changes. The actual assigned Vercel production origin must exactly match the Render setting. Git deployment triggers are disabled in the repository configuration. [Vercel build settings](https://vercel.com/docs/builds/configure-a-build) · [Private repositories on Hobby](https://vercel.com/docs/git) · [Git deployment controls](https://vercel.com/docs/project-configuration/git-configuration)

## Execution and persistence

The hosted collector starts a clean standard-library interpreter with a minimal environment. On Linux it forks one process per service, sharing read-only interpreter pages. A run creates six new HTTP processes bound to container loopback on ports 18700–18705. Only the authenticated API is published. The operator selects a service and an intervention from fixed enums. Four gateway requests per batch traverse the dependency graph. Every run has five initial healthy batches, six intervention batches and three recovery batches. The collector reads service counters and latencies and tears down all six processes. Interventions affect only this internal topology. The research datasets and original SQLite database stay on the local machine.

The same trained detector and graph-feature ranker as the local app score the measurements. A separate trained forecast uses history through the current batch. Its signals remain experimental and cannot create or resolve an incident. The original holdout evaluations and operational limitations are available at `/research/`. A hosted run can miss a fault, raise an early alert, or rank the wrong service. The UI preserves that verdict.

PostgreSQL records each committed batch, the original policy, first alert, latest forecast, terminal verdict and analyst review. Every session read, edit and deletion includes the authenticated owner. Reviews use expected revisions. The database serializes admissions, permits one active experiment, and fences writes after the five-minute crash lease. After an unclean restart an orphaned run becomes an interrupted archive when its lease expires. The collector checks its 210-second deadline between batches and uses bounded network timeouts. Operators can delete their own terminal sessions. There are eight retained sessions per operator, 32 total, four starts per operator per hour and 12 starts per hour overall. Deleting a session cannot reset its quota. The API also limits requests per worker to 240 per operator per minute and 60 failed authorizations per minute in aggregate.

The release directory contains only compressed byte-preserving copies of the two trusted joblib inputs and their manifest. Startup verifies the Python minor version, pinned library versions and hashes before deserialization. Repackage only from trusted originals using `python -m portfolio.package`. There is no hosted capture catalog or telemetry upload. For local use, `python -m sentinel.start` still enables the SQLite console. Historical SQLite files are retained locally and are never uploaded automatically.

## Verification and budget

To reproduce the capped Linux test, use Docker with cgroup v2 and the pinned Chromium driver. The harness creates and deletes its own PostgreSQL 17 and application containers. It publishes only the test API on host loopback, drives authenticated browser traffic and restarts the API against the same database.

```bash
docker build -t sentinel-live-check:local .
(cd frontend && npm ci && npx playwright install --only-shell chromium && NEXT_PUBLIC_SENTINEL_API=http://127.0.0.1:8100 npm run build:hosted)
python tests/hosted_check.py
```

In the 9 December 2026 release check on Linux arm64, the cold API became ready in 44.6 seconds. The API and its six services shared a 0.1-CPU, 512,000,000-byte cgroup with swap disabled. PostgreSQL ran outside that cgroup, as it would on Neon. Both experiments completed 14 freshly measured batches.

| Applied intervention | Observed HTTP traffic including dependencies | Wall time | Container CPU time | Trained-model verdict |
|---|---|---:|---:|---|
| Cache HTTP 503 | 392 requests, 72 errors | 79.0 s | 7.17 s | Detected at batch 9, ranked database first (incorrect root) |
| Healthy control | 392 requests, zero errors | 82.0 s | 7.39 s | False alert at batch 12, ranked cache first |

After an API restart, Chromium ran a third experiment with injected cache latency. The model ranked cache first. The peak across all three runs was 221,847,552 bytes of container memory, with zero OOM kills. Free-tier CPU contention can change latency distributions and model behavior. These are capacity and integration observations on a fixed topology. The original research dashboard reports independently collected evaluation data.

For a manual deployment smoke check, open Research anonymously, sign in to the live console, run a healthy control and a cache intervention, inspect the measured request counts and compare the intervention to the model verdict. Sign in with a second operator key and confirm a separate history. The first run after inactivity includes Render and Neon wake time.

₹0 is feasible for intermittent personal portfolio use within the providers’ allowances. Render Free specifies 0.1 CPU, 512 MB, idle spin-down and 750 shared instance-hours per month. Its bandwidth and build-minute allowances apply, and it can suspend services with unusually high outbound database traffic. Use a free workspace without a payment method for a hard billing boundary. Neon Free currently lists 100 CU-hours, 1 GB storage and 5 GB egress per project. Vercel Hobby is for personal, non-commercial use. These plans have no always-on availability guarantee. [Render compute sizes](https://render.com/docs/blueprint-spec) · [Render Free limits and billing](https://render.com/docs/free) · [Neon Free limits](https://neon.com/pricing) · [Vercel Hobby](https://vercel.com/docs/plans/hobby)
