# Manual portfolio deployment

Use one Vercel Hobby static site and one Render Free Python web service. Visitors open the Vercel production domain without an account. The existing local launcher still runs the full console, real HTTP lab and SQLite incident history. Neither provider needs access to a running local machine.

## 1. Create the Render service

In your Render Hobby workspace, choose **New → Blueprint**, connect the existing SENTINEL GitHub repository, select branch `main` and review the root `render.yaml`. Applying the Blueprint manually creates the service and starts its first build. The equivalent settings for **New → Web Service** are below.

| Render field | Value |
|---|---|
| Name | `sentinel-replay` (a unique available name is fine) |
| Runtime / instance | Python 3 / **Free**, one instance |
| Branch / root directory | `main` / leave blank |
| Build command | `python -m pip install --require-hashes -r requirements-api.lock` |
| Start command | `python -m uvicorn sentinel.public:app_factory --factory --host 0.0.0.0 --port $PORT --workers 1 --limit-concurrency 16 --backlog 32 --timeout-keep-alive 3 --no-proxy-headers` |
| Health check | `/health` |
| Auto-deploy | Off |

| Render environment variable | Value |
|---|---|
| `PYTHON_VERSION` | `3.13.6` |
| `SENTINEL_FRONTEND_ORIGIN` | Your exact Vercel **production** origin, e.g. `https://my-sentinel.vercel.app`, without a trailing slash |
| `OPENBLAS_NUM_THREADS`, `OMP_NUM_THREADS`, `MKL_NUM_THREADS` | Set each to `1` |
| `PORT`, `RENDER_EXTERNAL_HOSTNAME` | Supplied by Render. The API trusts this exact Render hostname. |

Use the planned Vercel project origin for the initial build. Copy the actual HTTPS service URL from the Render dashboard. Opening its `/health` path should return `{"status":"ready","mode":"recorded-replay"}`. Readiness follows model verification and inference for all four captures. The public process needs no secrets, persistent disk, model download, lab flags or database. For a custom API domain set `SENTINEL_PUBLIC_HOST` to that exact hostname and use it for API requests and Render health checks. [Render Free limits](https://render.com/docs/free) · [Blueprint specification](https://render.com/docs/blueprint-spec) · [Host headers on health checks](https://render.com/docs/health-checks)

## 2. Create the Vercel project

In your personal Hobby scope, choose **Add New → Project**, import the repo and configure the following values **before** selecting Deploy. Vercel reads `frontend/vercel.json` from the selected root.

| Vercel field | Value |
|---|---|
| Production branch / root directory | `main` / `frontend` |
| Framework preset | **Other** (static export) |
| Node.js | `22.x` |
| Install command | `npm ci` |
| Build command | `npm run build:portfolio` |
| Output directory | `out` |
| Production environment | `NEXT_PUBLIC_SENTINEL_API=https://YOUR-ACTUAL-SERVICE.onrender.com` using the origin from step 1, without a trailing slash |
| Production access | Public. Use the production domain in the portfolio link. |

The build command selects replay mode and exports both the replay console and the complete research dashboard as static files. The API origin is compiled into the bundle. Manually rebuild the frontend if the API origin changes. Copy the assigned Vercel production origin into Render's `SENTINEL_FRONTEND_ORIGIN` if it differs from the planned address, then apply the environment change and manually redeploy the backend. Preview domains are outside the allowlist. Git-triggered deploys are disabled in both configs. [Vercel build configuration](https://vercel.com/docs/builds/configure-a-build) · [Git deployment settings](https://vercel.com/docs/project-configuration/git-configuration) · [Deployment protection](https://vercel.com/docs/deployment-protection)

## 3. Check the hosted result

Open the Vercel production domain in a fresh private browser window. Select **Cache latency**, start playback and inspect batch 7. The first alert should identify Cache. In a second tab, choose **Healthy control** and confirm each tab keeps its own selection and position. Open **Research** directly at `/research/`. The page is static and remains available while Render wakes up. Render documents an idle spin-down after 15 minutes and a typical wake time of about one minute. The player retries a cold connection for up to roughly five minutes and then offers a manual retry. [Render Free web services](https://render.com/docs/free)

## Model provenance and data flow

The package contains byte-preserving compressed copies of the locally trained diagnosis and forecast bundles, a SHA-256 manifest, and four measured HTTP recordings. The separate release directory is the only model/capture directory tracked by Git. With the original trusted files available, reproduce it using the locked Python 3.13 environment and `python -m portfolio.package`. Review changes to both the inputs and the manifest together. Joblib deserialization trusts the release commit. The worker checks the Python minor version, six dependency versions and each input digest before using the corresponding bytes.

| Selection | Capture | Episode |
|---|---|---|
| Cache latency | live_holdout | 1 |
| Gateway HTTP errors | live_holdout | 8 |
| Healthy control | live_holdout | 0 |
| Gradual gateway latency | forecast_data | 1 |

Each worker startup feeds every recorded batch through the same first-alert engine as the local API and scores the forecast using only history through that batch. Intervention labels stay outside the feature frame. The worker serializes the results once and serves them from a fixed catalog. Visitors control playback, speed, scrubbing and service selection in per-tab memory. Reload starts a fresh replay. Public GET routes are limited to `/health`, `/scenarios` and `/scenarios/{id}`. Requests cannot create sessions, upload telemetry, trigger model loading or execute fault controls.

An error occurred during baseline calibration in holdout episode 2. The gateway-error example uses episode 8, which satisfies the existing healthy-baseline contract. The selected episodes illustrate model behavior. The research dashboard retains the complete original evaluations, including missed detections and false warnings. Forecast outputs are experimental and never trigger an incident.

## Resource verification

Render lists 0.1 CPU and 512 MB for the free web service. One worker builds four immutable responses (14, 14, 14 and 20 batches). There is no per-visitor server history. The start command limits concurrent connections/tasks, the listen backlog and keep-alive duration. Model execution happens once per process startup. A cold-start memory measurement includes imports, model loading, causal feature construction and inference. [Render compute sizes](https://render.com/docs/blueprint-spec)

The CI job `replay-capacity` starts the locked runtime on Linux in a container capped at **512,000,000 bytes**, with swap disabled and a 0.1 CPU quota. It verifies the enforced cgroup settings, waits for readiness, fetches all four recordings repeatedly with eight concurrent readers, and checks the cgroup peak after 96 responses. Its log reports both the worker RSS and the whole-container peak. This is a reproducible capacity check. In the [first capped Linux run](https://github.com/octotat-bot/sentinel-ai/actions/runs/47932569865/job/147024592334), the API was ready after 133.8 seconds. The worker peaked at 194,854,912 bytes RSS and the container reported a 157,417,472-byte memory peak. These metrics use different accounting. Actual hosted cold-start time also includes platform wake-up and routing.

```bash
docker build -f portfolio/Capacity.Dockerfile -t sentinel-capacity .
docker run --rm --network none --memory 512000000 --memory-swap 512000000 --cpus 0.1 sentinel-capacity
```

For the public browser check, build with the E2E origin and run the isolated runner. It serves the static export and packaged-model API on loopback, exercises cold-start recovery and independent playback, and exits both services. For the local browser suite, build the standard frontend with `npm run build` before running `python tests/browser_e2e.py`.

```bash
(cd frontend && NEXT_PUBLIC_SENTINEL_API=http://127.0.0.1:8100 npm run build:portfolio)
python tests/portfolio_browser.py
```
