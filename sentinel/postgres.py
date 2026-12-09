"""Owner-scoped experiment history and atomic admission on PostgreSQL."""
from contextlib import contextmanager
from datetime import datetime, timezone

from fastapi import HTTPException
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from .engine import initial_review

# Serialize admissions across workers, including brief overlap on rolling deploys.
ADMISSION_LOCK = 197501382
STATE = """CASE WHEN experiment->>'status'='running' AND expires_at<=now()
           THEN 'interrupted' ELSE experiment->>'status' END"""


class PostgresStore:
    def __init__(self, url):
        config = conninfo_to_dict(url)
        local = config.get("host") in ("localhost", "127.0.0.1", "::1")
        if not local and config.get("sslmode") != "verify-full":
            raise ValueError("Remote PostgreSQL requires sslmode=verify-full")
        self.pool = ConnectionPool(url, min_size=0, max_size=3, timeout=12, max_idle=45,
                                   kwargs={"row_factory": dict_row, "connect_timeout": 8,
                                           "prepare_threshold": None}, open=False)
        self.pool.open()
        try:
            with self.transaction() as db:
                db.execute("SELECT pg_advisory_xact_lock(%s)", (ADMISSION_LOCK,))
                db.execute("""CREATE TABLE IF NOT EXISTS sentinel_runs (
                    id text PRIMARY KEY, owner_id text NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
                    expires_at timestamptz NOT NULL DEFAULT now() + interval '5 minutes',
                    policy jsonb NOT NULL, experiment jsonb NOT NULL, timeline jsonb NOT NULL DEFAULT '[]',
                    incident jsonb, review jsonb NOT NULL, forecast jsonb)""")
                db.execute("""CREATE TABLE IF NOT EXISTS sentinel_start_limits (
                    principal text PRIMARY KEY, since timestamptz NOT NULL, starts int NOT NULL)""")
        except Exception:
            self.pool.close()
            raise

    @contextmanager
    def transaction(self):
        with self.pool.connection() as db:
            db.execute("SET LOCAL statement_timeout = '5s'")
            yield db

    def reserve(self, owner, session):
        with self.transaction() as db:
            db.execute("SELECT pg_advisory_xact_lock(%s)", (ADMISSION_LOCK,))
            counts = db.execute("""SELECT count(*) AS total, count(*) FILTER(WHERE owner_id=%s) AS owned,
                count(*) FILTER(WHERE experiment->>'status'='running' AND expires_at>now()) AS running
                FROM sentinel_runs""", (owner,)).fetchone()
            if counts["running"]:
                raise HTTPException(409, "An experiment is already running.")
            if counts["owned"] >= 8 or counts["total"] >= 32:
                raise HTTPException(409, "Session capacity reached. Delete a completed session to free space.")
            for principal, limit in ((owner, 4), ("*", 12)):
                admitted = db.execute("""INSERT INTO sentinel_start_limits VALUES (%s,now(),1)
                    ON CONFLICT(principal) DO UPDATE SET
                    starts=CASE WHEN sentinel_start_limits.since<=now()-interval '1 hour' THEN 1
                                ELSE sentinel_start_limits.starts+1 END,
                    since=CASE WHEN sentinel_start_limits.since<=now()-interval '1 hour' THEN now()
                               ELSE sentinel_start_limits.since END
                    WHERE sentinel_start_limits.since<=now()-interval '1 hour' OR sentinel_start_limits.starts<%s
                    RETURNING starts""", (principal, limit)).fetchone()
                if not admitted:
                    raise HTTPException(429, "Hourly experiment quota reached.")
            db.execute("""INSERT INTO sentinel_runs(id,owner_id,policy,experiment,review)
                VALUES (%s,%s,%s,%s,%s)""", (session.id, owner, Jsonb(session.policy),
                                             Jsonb(session.experiment), Jsonb(initial_review())))

    def append(self, owner, sid, result, forecast):
        entry = result["latest"]
        with self.transaction() as db:
            updated = db.execute("""UPDATE sentinel_runs SET timeline=timeline || %s,
                incident=COALESCE(incident,%s),forecast=%s WHERE owner_id=%s AND id=%s
                AND experiment->>'status'='running' AND expires_at>now()
                AND jsonb_array_length(timeline)=%s""",
                (Jsonb([entry]), Jsonb(result["incident"]) if result["incident"] else None,
                 Jsonb(forecast), owner, sid, entry["tick"])).rowcount
            if updated != 1:
                raise RuntimeError("Experiment lease expired or batch out of order")

    def finish(self, owner, sid, verdict):
        with self.transaction() as db:
            db.execute("""UPDATE sentinel_runs SET experiment=experiment || %s WHERE owner_id=%s
                       AND id=%s AND experiment->>'status'='running' AND expires_at>now()""",
                       (Jsonb(verdict), owner, sid))

    def summaries(self, owner):
        with self.transaction() as db:
            rows = db.execute(f"""SELECT id AS session_id,created_at,jsonb_array_length(timeline) AS batches,
                {STATE} AS experiment_status,incident->>'root_candidate' AS root_candidate,
                CASE WHEN incident IS NOT NULL THEN review->>'status' END AS review_status,
                (review->>'revision')::int AS review_revision FROM sentinel_runs
                WHERE owner_id=%s ORDER BY created_at DESC,id""", (owner,)).fetchall()
        return [{**row, "archived":row["experiment_status"] != "running"} for row in rows]

    def get(self, owner, sid):
        with self.transaction() as db:
            row = db.execute(f"SELECT *,{STATE} AS state FROM sentinel_runs WHERE owner_id=%s AND id=%s",
                             (owner, sid)).fetchone()
        if not row:
            raise HTTPException(404, "session not found")
        timeline = row["timeline"]
        return {"session_id":sid, "created_at":row["created_at"], **row["policy"], "timeline":timeline,
                "latest":timeline[-1] if timeline else None, "next_tick":len(timeline),
                "archived":row["state"] != "running", "incident":row["incident"],
                "review":row["review"] if row["incident"] else None,
                "experiment":{**row["experiment"], "status":row["state"]}}

    def forecast(self, owner, sid):
        with self.transaction() as db:
            row = db.execute("SELECT forecast FROM sentinel_runs WHERE owner_id=%s AND id=%s",
                             (owner,sid)).fetchone()
        if not row:
            raise HTTPException(404, "session not found")
        return row["forecast"] or {"status":"calibrating","score":None}

    def review(self, owner, sid, update):
        with self.transaction() as db:
            row = db.execute("SELECT incident,review FROM sentinel_runs WHERE owner_id=%s AND id=%s FOR UPDATE",
                             (owner,sid)).fetchone()
            if not row:
                raise HTTPException(404, "session not found")
            if not row["incident"] or row["review"]["revision"] != update.revision:
                raise HTTPException(409, "Review conflict or no recorded incident.")
            review = {"status":update.status, "note":update.note.strip(), "revision":update.revision+1,
                      "updated_at":datetime.now(timezone.utc).isoformat()}
            db.execute("UPDATE sentinel_runs SET review=%s WHERE owner_id=%s AND id=%s", (Jsonb(review),owner,sid))
            return review

    def delete(self, owner, sid):
        with self.transaction() as db:
            row = db.execute(f"SELECT {STATE} AS state FROM sentinel_runs WHERE owner_id=%s AND id=%s FOR UPDATE",
                             (owner, sid)).fetchone()
            if not row:
                raise HTTPException(404, "session not found")
            if row["state"] == "running":
                raise HTTPException(409, "Experiment is still running.")
            db.execute("DELETE FROM sentinel_runs WHERE owner_id=%s AND id=%s", (owner,sid))
