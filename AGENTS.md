# Working on SENTINEL

Start with README.md and PROGRESS.md. The project runs locally on macOS or Linux. Read frontend/AGENTS.md when changing the Next.js app.

- Inspect the worktree and remote ancestry before synchronizing. Preserve uncommitted work. Treat artifacts/ and data/ as user research data. Keep models, captures, local SQLite files and credentials out of Git.
- Reuse existing trusted joblib bundles. Training and collection write files. Use new output paths for research experiments and temporary directories for integration checks.
- Keep local servers and all six lab services on loopback, one API worker, one bounded lab run at a time. A session has one frozen first alert. Keep intervention labels and analyst annotations out of inference features.
- Use Python 3.13, Node 22, the committed platform locks and npm ci. See docs/engineering.md for exact installation commands. Preserve the dependency ranges as inputs when refreshing locks.
- Run the complete unittest suite with PyTorch installed, python -m sentinel.verify, the frontend production build and python tests/browser_e2e.py when verifying a release with local artifacts. CI uses the explicit browser fixture.
- Treat docs/*results.json as historical research records. Changing engineering code or passing a replay does not establish new performance. Forecasting is experimental and must never trigger operational alerts.
- Update PROGRESS.md with the checks actually executed, their scope and outstanding work. Commit only reviewed changes.

The hosted Docker entry point is `sentinel.hosted:app_factory`. Only this authenticated API listens on the public port. Keep the fixed internal targets, single worker, database admission lease and owner predicates on every session operation. The local API uses SQLite. The two trusted compressed model files and manifest under `portfolio/inputs/` are the only release artifact exception. Use `python -m portfolio.package` only with trusted models. Verify hosted changes with the production image, disposable PostgreSQL and a real browser using [the hosting guide](docs/portfolio.md).
