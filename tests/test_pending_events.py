from app.services.pending_events_service import PendingEvents


def test_pending_recovery_atomic_mark_and_compaction(tmp_path):
    queue = PendingEvents(tmp_path / "events.jsonl")
    first = queue.enqueue({"value": 1})
    second = queue.enqueue({"value": 2})
    queue.mark(first, "processed")
    queue.compact(keep_processed=0)
    records = queue.records()
    assert [record["event_id"] for record in records] == [second]
    assert records[0]["status"] == "pending"


def test_damaged_line_quarantined_only_once(tmp_path):
    queue = PendingEvents(tmp_path / "events.jsonl")
    queue.path.write_text("{bad\n", encoding="utf-8")
    assert queue.records() == []
    assert queue.records() == []
    assert queue.quarantine.read_text(encoding="utf-8").splitlines() == ["{bad"]
