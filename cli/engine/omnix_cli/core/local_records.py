"""Small local CLI ledgers for decisions, operational tasks and tags."""

from __future__ import annotations

import json
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from omnix_cli.core.exceptions import ProjectStateValidationError
from omnix_cli.core.state_manager import StateManager

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl


class LocalRecords:
    def __init__(self, state: StateManager) -> None:
        self.state = state
        self.path = state.project_dir / "cli_records.json"

    def read(self) -> dict[str, list[dict[str, Any]]]:
        if not self.path.exists():
            return {"decisions": [], "tasks": [], "tags": []}
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ProjectStateValidationError(
                f"Could not read local CLI records at {self.path}."
            ) from exc
        if not isinstance(value, dict) or any(
            not isinstance(value.get(key, []), list) for key in ("decisions", "tasks", "tags")
        ):
            raise ProjectStateValidationError(f"Local CLI records are invalid at {self.path}.")
        records = {key: value.get(key, []) for key in ("decisions", "tasks", "tags")}
        for kind, items in records.items():
            for index, item in enumerate(items):
                if not isinstance(item, dict) or not all(
                    isinstance(item.get(field), str) for field in ("id", "title")
                ):
                    raise ProjectStateValidationError(
                        f"Invalid local CLI record {kind}[{index}] at {self.path}."
                    )
        return records

    def add(self, kind: str, title: str, description: str = "") -> dict[str, Any]:
        if kind not in {"decisions", "tasks", "tags"}:
            raise ValueError("Unsupported local record type.")
        normalized = title.strip()
        if not normalized:
            raise ValueError("A title is required.")
        record = {
            "id": str(uuid4()),
            "title": normalized,
            "description": description.strip(),
            "created_at": datetime.now(UTC).isoformat(),
        }
        with self._write_lock():
            records = self.read()
            records[kind].append(record)
            self._write(records)
        return record

    def find(self, kind: str, record_id: str) -> dict[str, Any] | None:
        return next((item for item in self.read()[kind] if item.get("id") == record_id), None)

    def remove(self, kind: str, record_id: str) -> bool:
        with self._write_lock():
            records = self.read()
            retained = [item for item in records[kind] if item.get("id") != record_id]
            if len(retained) == len(records[kind]):
                return False
            records[kind] = retained
            self._write(records)
        return True

    def set_web_id(self, kind: str, record_id: str, web_id: str | None) -> None:
        with self._write_lock():
            records = self.read()
            record = next((item for item in records[kind] if item["id"] == record_id), None)
            if record is None:
                raise ProjectStateValidationError(
                    f"Could not save the web ID for {record_id}: the local record is missing."
                )
            record["web_id"] = web_id
            self._write(records)

    @contextmanager
    def _write_lock(self) -> Iterator[None]:
        try:
            self.state.project_dir.mkdir(parents=True, exist_ok=True)
            # Keep the lock file in place so all writers lock the same file across replacements.
            with self.path.with_suffix(".lock").open("a+b") as lock:
                if sys.platform == "win32":
                    lock.seek(0)
                    msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
                else:
                    fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
                yield
        except OSError as exc:
            raise ProjectStateValidationError(
                f"Could not update local CLI records at {self.path}: {exc}"
            ) from exc

    def _write(self, records: dict[str, list[dict[str, Any]]]) -> None:
        temporary = self.path.with_name(f".{self.path.name}.{uuid4()}.tmp")
        temporary.write_text(
            json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        temporary.replace(self.path)
