# Working on SENTINEL

Start with README.md and PROGRESS.md. The project runs locally on macOS or Linux. Read frontend/AGENTS.md when changing the Next.js app.

- Inspect the worktree and remote ancestry before synchronizing. Preserve uncommitted work. Treat artifacts/ and data/ as user research data. Keep models, captures, local SQLite files and credentials out of Git.
- Reuse existing trusted joblib bundles. Training and collection write files. Use new output paths for research experiments and temporary directories for integration checks.
- Keep all servers on loopback, one API worker, one bounded lab run at a time. A session has one frozen first alert. Keep intervention labels and analyst annotations out of inference features.
- Use Python 3.13, Node 22, the committed platform locks and npm ci. See docs/engineering.md for exact installation commands. Preserve the dependency ranges as inputs when refreshing locks.
- Run the complete unittest suite with PyTorch installed, python -m sentinel.verify, the frontend production build and python tests/browser_e2e.py when verifying a release with local artifacts. CI uses the explicit browser fixture.
- Treat docs/*results.json as historical research records. Changing engineering code or passing a replay does not establish new performance. Forecasting is experimental and must never trigger operational alerts.
- Update PROGRESS.md with the checks actually executed, their scope and outstanding work. Commit only reviewed changes.

The portfolio target is an explicit exception for the curated release inputs under `portfolio/inputs/`. Regenerate them only from trusted local bundles and the selected label-free captures with `python -m portfolio.package`. The public service is `sentinel.public:app_factory`, with read-only replay routes. Keep `sentinel.api:app`, SQLite history, and actual lab controls local. See [the manual hosting guide](docs/portfolio.md).
