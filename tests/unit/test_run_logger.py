import json

from truthforge.observability import RunLogger


def test_logger_forwards_written_event_to_callback(tmp_path):
    received = []
    logger = RunLogger(tmp_path, "run-1", "thread-1", event_callback=received.append)

    logger.emit("agent_start", node="claim", agent_id="claim", status="started")

    persisted = json.loads((tmp_path / "run-1.jsonl").read_text(encoding="utf-8"))
    assert received == [persisted]


def test_callback_failure_does_not_block_event_logging(tmp_path):
    def fail(_event):
        raise RuntimeError("UI unavailable")

    logger = RunLogger(tmp_path, "run-1", "thread-1", event_callback=fail)

    logger.emit("agent_start", node="claim", agent_id="claim", status="started")

    assert (tmp_path / "run-1.jsonl").is_file()
