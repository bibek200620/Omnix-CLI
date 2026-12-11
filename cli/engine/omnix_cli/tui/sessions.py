"""Shared local conversation switching for the native and Python terminals."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from omnix_cli.core.state_manager import StateManager
from omnix_cli.schemas.memory import ConversationEntry


def change_session(state: StateManager, action: str) -> tuple[str, list[ConversationEntry] | None]:
    memory = state.load_memory()
    session_dir = state.project_dir / "tui_sessions"
    legacy_active_path = session_dir / "active.json"
    archives = [path for path in session_dir.glob("*.json") if path != legacy_active_path]
    current = [entry.model_dump(mode="json") for entry in memory.conversations]
    active_id = memory.active_session_id
    if active_id is None:
        active_id = _legacy_session_id(legacy_active_path, current)
        if active_id is None and current:
            matching_ids = [
                path.stem
                for path in archives
                if _valid_session_id(path.stem) and _matches_history(path, current)
            ]
            # Shared prefixes leave the session identity ambiguous, so preserve every archive.
            if len(matching_ids) == 1:
                (active_id,) = matching_ids
    elif not _valid_session_id(active_id):
        raise ValueError("The active conversation has an invalid session ID.")

    if action == "new":
        next_id = str(uuid4())
        restored = []
        message = "New conversation started. The previous conversation is saved."
    else:
        previous = _latest_archive(archives, active_id)
        if previous is not None:
            next_id = previous["id"]
            restored = [
                ConversationEntry.model_validate(entry) for entry in previous["conversations"]
            ]
            title = previous.get("title") or "Untitled conversation"
        elif (
            memory.active_session_id is None
            and current
            and all(path.stem == active_id for path in archives)
        ):
            # An unsegmented workspace has one conversation to migrate.
            active_id = active_id or str(uuid4())
            next_id = active_id
            restored = memory.conversations
            title = _title(memory.conversations)
        else:
            return "No previous conversation is available to resume.", None
        message = f"Resumed conversation: {title}"

    if current:
        _save_archive(session_dir, active_id or str(uuid4()), _title(memory.conversations), current)

    # The transcript and its ID become active in one atomic memory replacement.
    memory.conversations = restored
    memory.active_session_id = next_id
    state.save_memory(memory)
    return message, restored


def _legacy_session_id(path: Path, current: list[dict[str, Any]]) -> str | None:
    active_id = _read_json(path).get("id")
    if not isinstance(active_id, str) or not _valid_session_id(active_id):
        return None
    archive_path = path.with_name(f"{active_id}.json")
    # An older failed switch may have left this ID pointing to a different conversation.
    if current and archive_path.exists() and not _matches_history(archive_path, current):
        return None
    return active_id


def _valid_session_id(session_id: str) -> bool:
    return (
        session_id.lower() != "active" and re.fullmatch(r"[a-zA-Z0-9_-]+", session_id) is not None
    )


def _matches_history(path: Path, current: list[dict[str, Any]]) -> bool:
    archived = _read_json(path).get("conversations")
    return isinstance(archived, list) and bool(archived) and current[: len(archived)] == archived


def _latest_archive(paths: list[Path], active_id: str | None) -> dict[str, Any] | None:
    archives = []
    for path in paths:
        if path.stem == active_id or not _valid_session_id(path.stem):
            continue
        archive = _read_json(path)
        if archive.get("id") == path.stem and isinstance(archive.get("conversations"), list):
            archives.append(archive)
    return max(archives, key=lambda item: str(item.get("updated_at", "")), default=None)


def _title(conversations: list[ConversationEntry]) -> str:
    first_user = next((entry.content for entry in conversations if entry.role == "user"), "")
    return first_user.splitlines()[0][:72] if first_user else "Untitled conversation"


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _save_archive(
    session_dir: Path, session_id: str, title: str, conversations: list[dict[str, Any]]
) -> None:
    session_dir.mkdir(parents=True, exist_ok=True)
    path = session_dir / f"{session_id}.json"
    temporary = path.with_suffix(f".{uuid4()}.tmp")
    payload = {
        "id": session_id,
        "title": title,
        "updated_at": datetime.now(UTC).isoformat(),
        "conversations": conversations,
    }
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)
