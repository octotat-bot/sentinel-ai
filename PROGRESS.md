# SENTINEL progress
## 9 December 2026 · Authenticated live hosting

The Docker service now runs the original six loopback HTTP services, collects new measurements for every experiment and performs inference with the two trusted trained bundles. The Vercel console accepts individual operator keys and serves the research dashboard publicly. Neon-compatible PostgreSQL persists per-operator timelines, frozen evidence, forecasts, reviews and verdicts. The local launcher still uses SQLite. The earlier read-only replay deployment described below is historical.

| Release check | Observed result |
|---|---|
| Python and local storage | 41 tests passed with PyTorch installed. The 14-batch saved-model verifier restored the SQLite archive exactly, rejected ingestion into the archive and confirmed durable deletion. |
| Frontend | Clean lockfile install, local production build, authenticated static export and Chromium workflow with the saved local model passed. |
| Model and research preservation | Both release bundles decompress to the exact original trained bytes. The historical result JSON and research dashboard snapshot have no changes. |
| Hosted release image | 0.1 CPU, 512 MB, swap disabled. Ready after 44.6 s. Peak 221,847,552 bytes across all three live experiments, including the browser after restart. The cache-error run detected at batch 9 and ranked database first. The healthy control false-alerted at batch 12. The latency run ranked the injected cache correctly. |
| PostgreSQL and access | Authenticated Chromium, exact restoration after backend restart, cross-owner denial, single-run admission race, expired lease, frozen incident, optimistic review conflicts, durable quotas, deletion and origin/host restrictions passed against disposable PostgreSQL 17. |
| Configuration | Render and Vercel configuration validated against their published schemas. Dependency consistency passed. |

The first constrained run measured 392 requests each for the cache-error and healthy-control scenarios, counting dependency traffic. The fault run observed 72 HTTP errors, the control observed zero, and peak container memory was 291,971,072 bytes. A repeat exposed a six-service readiness timeout. The Linux lab now starts its six workers from one clean interpreter. The collector remembers individual ready services, gives cold workers a bounded startup budget and sends internal HTTP directly to loopback. Every experiment still requires fresh healthy calibration.

Manual provisioning of the three providers, distribution of operator keys and the first hosted smoke test remain with the project owner. [Deployment settings and reproduction steps](docs/portfolio.md)

## 7 December 2026

Local main fast-forwarded from `76c4e31` to GitHub main `9aadd56` before development. The existing frontend agent instructions were retained and the existing npm lock was extended for the browser driver. The baseline passed 35 Python tests, saved-model restart verification, a production build and a Chromium check of the console and research route.

### Delivered

- The console now supports keyboard inspection of services, incident filtering, review status and investigation notes. Research comparisons remain available on their dedicated route.
- SQLite retains analyst reviews, session policy, first-alert evidence and lab verdicts across restarts. Optimistic revisions reject competing saves. Older snapshots remain readable. Interrupted runs have a distinct archive state.
- The local write boundary checks peer, host and browser origin. Raw lab workers accept collector traffic only at their fixed loopback endpoints. Full snapshots are fetched on session changes, and archives avoid carrying redundant inference rows.
- The Python runtime and full research environments have hash-locked dependencies. The npm lock includes Playwright. CI installs locked packages, runs the Python suite, makes a measured smoke capture, builds the console and exercises a browser fixture without private artifacts.
- The [engineering guide](docs/engineering.md), [research and viva guide](docs/research-report.md) and [agent instructions](AGENTS.md) cover ongoing maintenance, reproducibility, protocols and interpretation.

### Acceptance record

| Check | Observed local result |
|---|---|
| Full Python suite | 39 passed with PyTorch installed in a freshly installed macOS research environment. |
| Saved-model verifier | 14 recorded batches. First alert at batch 7, candidate cache. Exact history and policy restoration, archive write rejection and disposable-session deletion passed. |
| Forecast integration | Recorded forecast episode 1 produced 13 scored batches and exercised calibration, below-threshold, experimental-signal and already-above-limit states. |
| Frontend build | Both routes compiled and prerendered. A separate clean directory installed successfully with npm ci. |
| Production browser workflow | Chromium passed using the saved model and again using the CI fixture. Checked keyboard inspection, review persistence, research navigation, a real 14-batch HTTP intervention, terminal verdict, archive restoration and layout at 375px. |
| One-command launcher | Both loopback servers started with the existing models and a temporary SQLite database. An interrupt stopped both and freed ports 3000 and 8000. |
| Independent engineering smoke capture | 3 episodes, 144 telemetry rows, 300 observed requests including dependency calls and 6 HTTP errors. |
| Dependency checks | The macOS research lock installed and passed dependency consistency checks. The Linux x86-64 CPU lock resolved in a cross-platform dry run. npm audit and pip-audit of the 46 locked macOS research packages reported zero known advisories. |
| Preservation | SHA-256 checks matched for all 420 original files inventoried under artifacts/ and data/. The historical result JSON and the bundled dashboard snapshot are unchanged. |

During browser testing, one live cache-error run completed without a latched incident. The lab reported the missed incident. The software checks require an honest verdict and use a separate recorded incident to exercise review persistence. These checks do not revise the research metrics.

## 8 December 2026

GitHub Actions passed both Ubuntu jobs for `1d16d5b`. The Python job installed the Linux CPU research lock, ran the unit suite and verified a measured HTTP capture. The frontend job built the production console and passed the Chromium workflow with fixture inference. [Workflow run](https://github.com/octotat-bot/sentinel-ai/actions/runs/47878136576)

Future claims about unseen topologies or fault families require a new, independently collected evaluation. Forecasting remains experimental and cannot trigger an operational alert.

### Public portfolio preparation

Added a standalone read-only replay service and a static portfolio build. Four curated recordings use the shipped, version-checked diagnosis and forecast bundles. Browser tests cover cold-start recovery, independent visitor state, evidence, keyboard controls and research navigation. CI exercises the Linux runtime under Render Free memory and CPU limits. The hosting configuration disables automatic Git deployments. See [manual hosting settings](docs/portfolio.md).

The Linux capacity job served 96 requests from eight concurrent clients under the 512 MB / 0.1 CPU cap. Peak worker RSS was 195 MB and readiness took 134 seconds. The portfolio retries a sleeping backend for up to five minutes.
