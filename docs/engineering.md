# Running and maintaining SENTINEL

## Runtime and dependency locks

The verified workstation uses CPython 3.13.6 on Apple Silicon and Node 22.23.2. The API lock contains the diagnosis and forecast dependencies. The two research locks also pin PyTorch, PyArrow and the Hugging Face client for neural comparisons and benchmark reproduction. Use an activated, project-local environment and choose one installation command.

| Target | Installation |
|---|---|
| API and UI | `python -m pip install --require-hashes -r requirements-api.lock` |
| Docker hosted runtime with PostgreSQL | `python -m pip install --require-hashes -r requirements-hosted.lock` |
| Full research environment, macOS 14+ arm64 | `python -m pip install --require-hashes -r requirements-research-macos.lock` |
| Full research environment, Linux x86-64 CPU | `python -m pip install --require-hashes --extra-index-url https://download.pytorch.org/whl/cpu -r requirements-research-linux.lock` |
| Dashboard and browser driver | `cd frontend && npm ci` |

Python lockfiles pin transitive versions and distribution hashes. Their headers record the uv compile commands. Regenerate the macOS lock on its target platform. The Linux resolver selects the CPU build of torch. Run installation and integration checks in a fresh environment after each lock refresh. A version-compatible joblib runtime and matching feature contract are required to load the saved model. Use locally generated, trusted artifacts.

## Data and process boundaries

```mermaid
flowchart LR
  UI[Browser on port 3000] --> API[FastAPI on port 8000]
  API --> Lab[One local lab worker]
  Lab --> Services[Six loopback HTTP services]
  Services --> Batch[Unlabeled six-service batch]
  Batch --> Detector[Healthy calibration and RF detector]
  Detector --> Incident[First alert and frozen ranking]
  Incident --> Store[(SQLite)]
  Lab -->|Terminal verdict| Store
  API -->|Versioned analyst review| Store
  Batch -.-> Forecast[Experimental forecast]
  Forecast -.-> UI
```

The launcher binds both application servers to IPv4 loopback. The collector owns six child processes on ports 18700–18705. The FastAPI host allowlist and browser write-origin checks cover session, review and lab routes. The HTTP lab workers accept collector requests for their own numeric loopback address and port and reject browser-origin requests. This design assumes a trusted local OS account. Tunneling, reverse proxying and multi-worker deployment fall outside the operating scope.

The default SQLite file is `artifacts/sentinel.sqlite3`. Set `SENTINEL_DB_PATH` to choose another path before startup. The engine holds a lock across validation, inference and snapshot commit. The in-memory session advances after SQLite commits. The engine stores up to 32 sessions with 300 batches each. Storage writes one complete snapshot per batch, so write cost grows with session length. The dashboard polls lightweight session summaries and requests full telemetry when the selected session changes.

## Incident lifecycle

| Event | Durable effect |
|---|---|
| Detector meets persistence threshold | Latch one first alert, candidate scores, telemetry and original policy. Initialize review as open. |
| Analyst saves a review | `PUT /sessions/{id}/review` takes status, note and expected revision. Allowed statuses are open, investigating and resolved. Notes are limited to 2,000 characters. |
| Another tab saves first | HTTP 409 preserves the saved review. The editor keeps the local draft and can reload the current version. |
| Local experiment finishes | Store the selected intervention, terminal outcome, candidate and alert tick alongside the session. A run still in progress at restart displays as interrupted. |
| Backend restarts | Restore telemetry as an archive. Retain review edits and terminal lab outcomes. Older snapshots with a first alert start with an open review and no recorded verdict. |
| Operator deletes an archive | The confirmed action removes the SQLite session and its review. Independently saved capture files remain on disk. |

Resolution is an analyst decision. A falling detector score or experimental forecast cannot resolve an incident. The latest saved note replaces the previous note. The local SQLite console uses a single analyst workspace. The hosted PostgreSQL console scopes sessions and revisions to the authenticated operator. Both store the latest review.

## Verification

```bash
python -m unittest discover -s tests -v
python -m sentinel.verify
(cd frontend && npm ci && npm run build && npx playwright install chromium)
python tests/browser_e2e.py
python -m sentinel.start --check
```

The verifier uses the local saved diagnosis model and recorded holdout episode 1. It restarts the application lifespan against a temporary database, checks exact evidence and policy restoration, rejects archive ingestion, and verifies durable deletion inside that database.

The browser runner starts the production frontend and two successive API processes. It allocates a temporary database and lab capture directory, submits a review, exercises keyboard graph inspection and research navigation, runs a measured intervention, and checks the archived review and verdict at mobile width. The harness requires ports 3000, 8000 and 18700–18705. It cleans up its own processes. The optional `--fixture` switch supplies a deterministic inference double and sample batches on a clean CI checkout.

## Audit findings

- Two reviewers could otherwise overwrite each other's work. The expected revision and database-first commit protect saved notes, including on archived sessions.
- The launcher ignores forwarded address headers. The API checks the client address on writes in addition to checking the Host and browser Origin. Session deletion checks for a running experiment under the same lock as the delete.
- Archive restoration previously copied every telemetry row into a second inference-only list. Archived sessions no longer allocate that copy. Their timeline remains available for evidence inspection.
- Lab outcome and incident evidence have different sources. An intervention choice is stored as experiment metadata and never enters the model feature frame.
- The API-only installation omits the optional neural research stack. CI installs the Linux research lock before running Python tests to exercise the GNN suite.
- Closed sessions and labels survive a restart only when written to disk. Experimental forecast values remain transient. A partial capture can preserve partial telemetry without a completed verdict.
