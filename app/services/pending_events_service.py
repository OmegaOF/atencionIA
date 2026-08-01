import json
import logging
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

from filelock import FileLock

logger = logging.getLogger(__name__)


class PendingEvents:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = FileLock(str(self.path) + ".lock")
        self.quarantine = self.path.with_suffix(self.path.suffix + ".quarantine")

    def enqueue(self, payload: dict, source: str = "webhook") -> str:
        event = {
            "event_id": str(uuid.uuid4()),
            "received_at": datetime.now(timezone.utc).isoformat(),
            "source": source, "payload": payload, "status": "pending",
            "attempts": 0, "last_error": None,
        }
        with self.lock:
            with self.path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(event, ensure_ascii=False) + "\n")
                stream.flush()
                os.fsync(stream.fileno())
        logger.info("Evento encolado: %s", event["event_id"])
        return event["event_id"]

    def records(self) -> list[dict]:
        with self.lock:
            return self._read_unlocked()

    def _read_unlocked(self) -> list[dict]:
        if not self.path.exists():
            return []
        records, damaged = [], []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                damaged.append(line)
        if damaged:
            existing = set(self.quarantine.read_text(encoding="utf-8").splitlines()) \
                if self.quarantine.exists() else set()
            new_lines = [line for line in damaged if line not in existing]
            if new_lines:
                with self.quarantine.open("a", encoding="utf-8") as stream:
                    stream.write("\n".join(new_lines) + "\n")
                logger.error("Se aislaron %s líneas JSONL dañadas", len(new_lines))
            self._atomic_write(records)
        return records

    def mark(self, event_id: str, status: str, error: str | None = None) -> None:
        with self.lock:
            rows = self._read_unlocked()
            for row in rows:
                if row["event_id"] == event_id:
                    row["status"] = status
                    row["attempts"] += 1
                    row["last_error"] = error
                    break
            self._atomic_write(rows)

    def compact(self, keep_processed: int = 100) -> None:
        with self.lock:
            rows = self._read_unlocked()
            pending = [row for row in rows if row.get("status") != "processed"]
            processed_rows = [row for row in rows if row.get("status") == "processed"]
            processed = processed_rows[-keep_processed:] if keep_processed else []
            self._atomic_write(pending + processed)

    def _atomic_write(self, rows: list[dict]) -> None:
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(
            "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
            encoding="utf-8",
        )
        os.replace(temporary, self.path)
