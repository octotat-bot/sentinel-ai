# Persistent local session history

M07B research route was visually verified by the project owner; its tables match the recorded research summaries. This does not constitute a new experiment.

The API now defaults to SQLite at artifacts/sentinel.sqlite3 (override with SENTINEL_DB_PATH). Each successful batch and its first-alert record are saved transactionally before advancing memory. Sessions preserve the calibration/threshold/persistence settings from their original run. On restart they are loaded as read-only archives; forecasts are not recomputed. The database is local and ignored by Git. No new packages or migration of pre-feature in-memory sessions are required or possible.

## Verify
1. Stop the backend, pull main, run python -m unittest discover -s tests -v.
2. Start the backend with SENTINEL_ENABLE_LAB=1 and optional SENTINEL_FORECAST_PATH=artifacts/forecast_ml/model.joblib, as in M07.
3. Restart the frontend with npm run dev. Run a fresh experiment in the browser and wait for completion.
4. Stop/restart only the backend with the same command. Refresh the browser and select the archived session. The original graph, detector timeline and first-alert evidence should be retained. The archived-session banner indicates read-only state.
5. Optionally test the explicitly confirmed archive deletion. Never delete the database to test ordinary restart persistence.

Limitations: single backend process, maximum 32 total sessions (including archives), maximum 300 batches per session. A full history requires explicitly deleting an archived session to free capacity. In M08 lab status itself was not persisted; raw completed lab captures remain in artifacts/lab even if session history is deleted. Sessions from before this feature cannot be recovered. A crash may preserve a partial session, which is also read-only after restart. No authentication, production database deployment, or automated recovery claims. The subsequent [engineering guide](engineering.md) documents durable lab outcomes and the verified restart workflow.
