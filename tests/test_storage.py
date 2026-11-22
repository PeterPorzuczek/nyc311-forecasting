from datetime import timedelta

import pytest

from pipeline.common import LeaseLost, utcnow
from tests.test_api import row

pytestmark = pytest.mark.integration


def test_batch_idempotence_transitions_and_quarantine(mongo):
    rows = [row(str(i), descriptor="A") for i in range(501)]
    with mongo.lease() as lease:
        assert mongo.bulk_upsert_documents(rows, "first", lease)["inserted"] == 501
        assert mongo.bulk_upsert_documents(rows, "repeat", lease)["unchanged"] == 501
        changed = row("0", descriptor="B", closed_date="2026-11-05T01:00:00")
        assert mongo.bulk_upsert_documents([changed, rows[0]], "transitions", lease)["source_changed"] == 2
        assert mongo.bulk_upsert_documents([{"unique_key": "bad"}, {}], "bad", lease)["quarantined"] == 2
    assert mongo.db.raw_current.count_documents({}) == 501
    assert mongo.db.raw_history.count_documents({}) == 503
    current = mongo.db.raw_current.find_one({"_id": "0"})
    assert current["revision"] == 3
    assert "closed_date" not in current["source_payload"]
    assert mongo.db.quarantine.count_documents({}) == 2


@pytest.mark.parametrize("boundary", ["prepared", "authorized", "history", "current", "applied"])
def test_batch_recovery_boundaries(mongo, boundary):
    rows = [row(str(i)) for i in range(5)]
    with pytest.raises(RuntimeError, match="Injected"):
        with mongo.lease() as lease:
            mongo.bulk_upsert_documents(rows, "original", lease, fail_at=boundary)
    with mongo.lease() as lease:
        assert mongo.db.raw_current.count_documents({}) == (0 if boundary == "prepared" else 5)
        mongo.bulk_upsert_documents(rows, "retry", lease)
    assert mongo.db.raw_current.count_documents({}) == 5
    assert mongo.db.raw_history.count_documents({}) == 5
    assert mongo.db.pipeline_locks.find_one({"_id": "ingestion"})["pending"] is None


def test_partial_batch_replay_preserves_newer_sequence(mongo):
    rows = [row(str(i)) for i in range(5)]
    with mongo.lease() as lease:
        with pytest.raises(RuntimeError):
            mongo.bulk_upsert_documents(rows, "original", lease, fail_at="history")
        state = mongo.db.pipeline_locks.find_one({"_id": "ingestion"})
        op = mongo.db.journal.find_one({"_id": state["pending"]})
        first = op["mutations"][0]["document"]
        mongo.db.raw_current.insert_one({**first, "write_sequence": state["sequence"], "operation_id": op["_id"] + ":0"})
        lease.recover()
        mongo.bulk_upsert_documents([row("0", descriptor="new")], "new", lease)
        with pytest.raises(RuntimeError, match="Injected"):
            lease._apply_batch(op, state["sequence"], fail_at="current")
    assert mongo.db.raw_current.count_documents({}) == 5
    assert mongo.db.raw_history.count_documents({}) == 6
    assert mongo.db.raw_current.find_one({"_id": "0"})["source_payload"]["descriptor"] == "new"


def test_identity_changes_removed_fields_and_history(mongo):
    with mongo.lease() as lease:
        a = row(status="Open", descriptor="A", incident_zip="00123")
        assert mongo.observe(a, "run", lease) == "inserted"
        assert mongo.observe(a, "run2", lease) == "unchanged"
        mongo.observe(row("2"), "run", lease)
        b = {**a, "status": "Closed", "closed_date": "2026-11-04T01:00:00", "descriptor": "B"}
        assert mongo.observe(b, "run", lease) == "source_changed"
        assert mongo.observe(a, "run", lease) == "source_changed"
        assert mongo.observe({**a, ":updated_at": "2026-11-05T00:00:00Z"}, "run", lease) == "unchanged"
        assert mongo.observe({"created_date": a["created_date"]}, "run", lease) == "quarantined"
    current = mongo.db.raw_current.find_one({"_id": "1"})
    assert "closed_date" not in current["source_payload"]
    assert current["source_payload"]["incident_zip"] == "00123"
    assert current["revision"] == 3
    assert mongo.db.raw_current.count_documents({}) == 2
    assert [r["source_payload"]["descriptor"] for r in mongo.db.raw_history.find({"unique_key": "1"}).sort("revision")] == ["A", "B", "A"]
    assert mongo.db.quarantine.count_documents({}) == 1


@pytest.mark.parametrize("boundary", ["prepared", "authorized", "history", "current", "applied"])
def test_recover_every_journal_boundary(mongo, boundary):
    before = utcnow()
    with pytest.raises(RuntimeError, match="Injected"):
        with mongo.lease() as lease:
            mongo.observe(row(), "original", lease, fail_at=boundary)
    with mongo.lease() as lease:
        recovered = mongo.db.raw_current.find_one({"_id": "1"})
        if boundary == "prepared":
            assert recovered is None
        else:
            assert recovered["ingestion_run_id"] == "original"
            assert recovered["first_seen_at"] >= before
        mongo.observe(row(), "retry", lease)
    assert mongo.db.raw_current.count_documents({}) == 1
    assert mongo.db.raw_history.count_documents({}) == 1


def test_conflict_takeover_and_delayed_writer_cas(mongo):
    old = mongo.lease(owner="old").__enter__()
    try:
        with pytest.raises(LeaseLost):
            mongo.lease(owner="competitor").__enter__()
        with pytest.raises(RuntimeError):
            mongo.observe(row(descriptor="A"), "old", old, fail_at="history")
        op = mongo.db.journal.find_one({"status": "prepared", "history": {"$ne": None}})
        sequence = mongo.db.pipeline_locks.find_one({"_id": "ingestion"})["sequence"]
        old.stop.set()
        mongo.db.pipeline_locks.update_one({"_id": "ingestion"}, {"$set": {"expires_at": utcnow() - timedelta(seconds=1)}})
        with mongo.lease(owner="new") as new:
            mongo.observe(row(descriptor="B"), "new", new)
            with pytest.raises(LeaseLost):
                mongo.observe(row(descriptor="C"), "old", old)
            # Simulate an already in-flight predecessor write after the lease
            # check: the storage-side sequence CAS rejects its stale document.
            from pymongo.errors import DuplicateKeyError
            with pytest.raises(DuplicateKeyError):
                mongo.db.raw_current.replace_one({"_id": "1", "write_sequence": {"$lt": sequence}},
                    {**op["document"], "write_sequence": sequence}, upsert=True)
        assert mongo.db.raw_current.find_one({"_id": "1"})["source_payload"]["descriptor"] == "B"
    finally:
        old.__exit__(None, None, None)


def test_stale_observation_does_not_revert(mongo):
    with mongo.lease() as lease:
        mongo.observe(row(descriptor="new"), "new", lease)
        assert mongo.observe(row(descriptor="old"), "old", lease, utcnow() - timedelta(days=1)) == "stale_ignored"
        assert mongo.bulk_upsert("raw_current", []) == {"upserted": 0, "modified": 0}
