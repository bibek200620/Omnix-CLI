"""Exercise conversation switches through both terminal frontends."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput
from typer.core import TyperGroup
from typer.main import get_command

from omnix_cli.bridge import Bridge
from omnix_cli.cli.main import app
from omnix_cli.core.state_manager import StateManager
from omnix_cli.memory.memory_manager import MemoryManager
from omnix_cli.schemas.memory import ConversationEntry, ConversationRole
from omnix_cli.tui.app import TerminalApp


def _frontend(workspace: Path, frontend: str, action: str | None = None) -> tuple[str, list[str]]:
    if frontend == "bridge":
        bridge = Bridge(workspace)
        events: list[dict[str, Any]] = []
        bridge.emit = events.append
        if action is None:
            bridge.start()
        else:
            bridge._handle_session({"id": "switch", "type": f"session_{action}"})
        event = events[-1]
        return event["event"], [item["text"] for item in event.get("conversation", [])]

    command = get_command(app)
    assert isinstance(command, TyperGroup)
    with create_pipe_input() as pipe:
        ui = TerminalApp(command, workspace, input=pipe, output=DummyOutput())
        if action is None:
            return "ready", [entry.text for entry in ui.entries]
        asyncio.run(ui.submit(f"/{action}"))
        if any(entry.heading == f"Failed /{action}" for entry in ui.entries):
            return "error", []
        return "session", [entry.text for entry in ui.entries]


@pytest.fixture
def legacy_workspace(tmp_path: Path) -> StateManager:
    state = StateManager(tmp_path)
    state.init_project(project_name="Session recovery")
    MemoryManager(state).add_conversation(ConversationRole.USER, "Original conversation")
    session_dir = state.project_dir / "tui_sessions"
    session_dir.mkdir()
    (session_dir / "active.json").write_text('{"id":"original"}', encoding="utf-8")
    previous = ConversationEntry(role=ConversationRole.USER, content="Previous conversation")
    (session_dir / "previous.json").write_text(
        json.dumps(
            {
                "id": "previous",
                "title": previous.content,
                "conversations": [previous.model_dump(mode="json")],
            }
        ),
        encoding="utf-8",
    )
    return state


@pytest.mark.parametrize("frontend", ["bridge", "fallback"])
@pytest.mark.parametrize("action", ["new", "resume"])
def test_switch_works_when_legacy_active_marker_cannot_be_replaced(
    legacy_workspace: StateManager, monkeypatch: pytest.MonkeyPatch, frontend: str, action: str
) -> None:
    marker = legacy_workspace.project_dir / "tui_sessions" / "active.json"
    replace = Path.replace

    def fail_legacy_marker(source: Path, destination: Path) -> Path:
        if destination == marker:
            raise OSError("injected active.json failure")
        return replace(source, destination)

    monkeypatch.setattr(Path, "replace", fail_legacy_marker)
    assert _frontend(legacy_workspace.workspace, frontend, action)[0] == "session"
    assert marker.read_text(encoding="utf-8") == '{"id":"original"}'
    assert _frontend(legacy_workspace.workspace, frontend, "resume") == (
        "session",
        ["Original conversation"],
    )


@pytest.mark.parametrize("frontend", ["bridge", "fallback"])
@pytest.mark.parametrize("action", ["new", "resume"])
def test_switch_preserves_both_archives_when_legacy_history_matches_two_prefixes(
    legacy_workspace: StateManager, frontend: str, action: str
) -> None:
    state = legacy_workspace
    session_dir = state.project_dir / "tui_sessions"
    (session_dir / "active.json").unlink()
    memory_manager = MemoryManager(state)
    memory_manager.add_conversation(ConversationRole.USER, "Shared follow-up")
    memory_manager.add_conversation(ConversationRole.USER, "Only in the active conversation")
    entries = state.load_memory().conversations
    for length, session_id in enumerate(("short-prefix", "long-prefix"), start=1):
        (session_dir / f"{session_id}.json").write_text(
            json.dumps(
                {
                    "id": session_id,
                    "updated_at": f"2026-01-0{length}T00:00:00+00:00",
                    "conversations": [entry.model_dump(mode="json") for entry in entries[:length]],
                }
            ),
            encoding="utf-8",
        )
    existing_archives = {path: path.read_bytes() for path in session_dir.glob("*.json")}

    expected = [] if action == "new" else [entry.content for entry in entries[:2]]
    result = _frontend(state.workspace, frontend, action)
    assert {path: path.read_bytes() for path in existing_archives} == existing_archives
    assert result == ("session", expected)
    (outgoing_path,) = set(session_dir.glob("*.json")) - existing_archives.keys()
    outgoing = json.loads(outgoing_path.read_text(encoding="utf-8"))
    assert outgoing["id"] == outgoing_path.stem
    assert outgoing["conversations"] == [entry.model_dump(mode="json") for entry in entries]
    assert _frontend(state.workspace, frontend, "resume") == (
        "session",
        [entry.content for entry in entries],
    )


@pytest.mark.parametrize("frontend", ["bridge", "fallback"])
@pytest.mark.parametrize("action", ["new", "resume"])
@pytest.mark.parametrize("failure", ["archive", "memory", "memory without legacy marker"])
def test_switch_write_failure_keeps_history_available_after_reopen_and_retry(
    legacy_workspace: StateManager,
    monkeypatch: pytest.MonkeyPatch,
    frontend: str,
    action: str,
    failure: str,
) -> None:
    state = legacy_workspace
    archive_path = state.project_dir / "tui_sessions" / "original.json"
    failing_path = archive_path if failure == "archive" else state.memory_path
    if failure == "memory without legacy marker":
        archive_path.with_name("active.json").unlink()
    original_memory = state.memory_path.read_bytes()
    replace = Path.replace

    def fail_write(source: Path, destination: Path) -> Path:
        if destination == failing_path:
            raise OSError(f"injected {failure} failure")
        return replace(source, destination)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", fail_write)
        assert _frontend(state.workspace, frontend, action)[0] == "error"
        assert state.memory_path.read_bytes() == original_memory
        assert _frontend(state.workspace, frontend) == ("ready", ["Original conversation"])

    MemoryManager(state).add_conversation(ConversationRole.USER, "Follow-up after failure")
    expected = [] if action == "new" else ["Previous conversation"]
    assert _frontend(state.workspace, frontend, action) == ("session", expected)
    assert _frontend(state.workspace, frontend, "resume") == (
        "session",
        ["Original conversation", "Follow-up after failure"],
    )
    if action == "new":
        assert _frontend(state.workspace, frontend, "resume") == (
            "session",
            ["Previous conversation"],
        )
