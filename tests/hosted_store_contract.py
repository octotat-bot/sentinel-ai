"""Run inside the release image, in a dedicated disposable PostgreSQL database."""
from concurrent.futures import ThreadPoolExecutor
import os
from types import SimpleNamespace
from uuid import uuid4

from fastapi import HTTPException
from sentinel.engine import ReviewUpdate
from sentinel.postgres import PostgresStore


def session():
    return SimpleNamespace(id=uuid4().hex, policy={}, experiment={"status":"running"})


def expect(status, operation, *args):
    try:
        operation(*args)
    except HTTPException as exc:
        assert exc.status_code == status, exc.status_code
    else:
        raise AssertionError("Expected HTTP " + str(status))


def main():
    url = os.environ["DATABASE_URL"].rsplit("/", 1)[0] + "/sentinel_contract"
    store = PostgresStore(url)
    try:
        def acquire(owner):
            record = session()
            try:
                store.reserve(owner,record)
                return owner, record.id
            except HTTPException as exc:
                assert exc.status_code == 409
        with ThreadPoolExecutor(2) as workers:
            winners = [w for w in workers.map(acquire,("op1","op2")) if w]
        assert len(winners) == 1
        owner, sid = winners[0]
        # Storage contract fixtures cover review and crash paths independently of ML outcomes.
        first = {"root_candidate":"cache", "first_alert_tick":0}
        store.append(owner,sid,{"latest":{"tick":0},"incident":first},{"tick":0})
        store.append(owner,sid,{"latest":{"tick":1},"incident":{"root_candidate":"orders"}},{"tick":1})
        assert store.get(owner,sid)["incident"] == first
        update = ReviewUpdate(status="investigating", note="Confirmed", revision=0)
        assert store.review(owner,sid,update)["revision"] == 1
        expect(409,store.review,owner,sid,update)
        with store.transaction() as db:
            db.execute("UPDATE sentinel_runs SET expires_at=now() WHERE id=%s",(sid,))
        assert store.get(owner,sid)["experiment"]["status"] == "interrupted"
        store.finish(owner,sid,{"status":"complete"})
        assert store.get(owner,sid)["experiment"]["status"] == "interrupted"
        store.delete(owner,sid)
        for _ in range(3):
            record = session()
            store.reserve(owner,record)
            store.finish(owner,record.id,{"status":"complete"})
            store.delete(owner,record.id)
        expect(429,store.reserve,owner,session())
        for _ in range(8):
            record = session()
            identity = record.id[:8]
            store.reserve(identity,record)
            store.finish(identity,record.id,{"status":"complete"})
        expect(429,store.reserve,"new",session())
    finally:
        store.pool.close()
    print("PostgreSQL admission race, crash lease, frozen incident, review revision and durable quotas passed.")


if __name__ == "__main__":
    main()
