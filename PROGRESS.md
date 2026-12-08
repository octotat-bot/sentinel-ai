# SENTINEL progress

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
