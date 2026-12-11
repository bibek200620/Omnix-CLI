from __future__ import annotations

from multiprocessing import get_context
from multiprocessing.synchronize import Event
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from typer.testing import CliRunner

from omnix_cli.cli.main import app
from omnix_cli.core.local_records import LocalRecords
from omnix_cli.core.state_manager import StateManager
from omnix_cli.integrations.omnix_auth import OmnixAuthError

runner = CliRunner()


@pytest.mark.parametrize("command", ["tasks", "decisions"])
@pytest.mark.parametrize(
    "data",
    [b"{", b'{"tasks":[null],"decisions":[null]}', b'{"tasks":[{}],"decisions":[{}]}'],
)
def test_list_reports_malformed_local_records_without_changing_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, command: str, data: bytes
) -> None:
    state = StateManager(tmp_path)
    state.init_project(project_name="Local record tests")
    ledger = LocalRecords(state).path
    ledger.write_bytes(data)

    def unexpected_api(workspace: Path) -> None:
        pytest.fail("A malformed ledger should be reported before accessing the API")

    monkeypatch.setattr(f"omnix_cli.cli.commands.{command}._api", unexpected_api)

    result = runner.invoke(app, [command, "--workspace", str(tmp_path)])

    assert result.exit_code == 1
    assert "cli_records.json" in result.stderr
    assert isinstance(result.exception, SystemExit)
    assert ledger.read_bytes() == data


@pytest.mark.parametrize("command", ["tasks", "decisions"])
def test_list_accepts_missing_and_valid_local_records(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    state = StateManager(tmp_path)
    state.init_project(project_name="Local record tests")
    local = LocalRecords(state)

    def offline_api(workspace: Path) -> None:
        raise OmnixAuthError("Not logged in")

    monkeypatch.setattr(f"omnix_cli.cli.commands.{command}._api", offline_api)
    args = [command, "--workspace", str(tmp_path)]
    assert runner.invoke(app, args).exit_code == 0
    assert not local.path.exists()
    local.add(command, "Valid record")
    result = runner.invoke(app, args)
    assert result.exit_code == 0
    assert "Valid record" in result.stdout


def add_concurrent_record(workspace: Path, command: str, started: Event, read: Event) -> None:
    read_records = LocalRecords.read

    def signal_read(local: LocalRecords):
        records = read_records(local)
        read.set()
        return records

    with patch.object(LocalRecords, "read", signal_read):
        started.set()
        result = runner.invoke(app, [command, "add", "Concurrent record", "-w", str(workspace)])
    assert result.exit_code == 0, result.exception
    assert "Saved local" in result.stdout


@pytest.mark.parametrize(
    ("command", "action", "concurrent_command"),
    [
        ("tasks", "add", "decisions"),
        ("tasks", "publish", "decisions"),
        ("decisions", "publish", "tasks"),
    ],
)
def test_overlapping_record_commands_preserve_both_updates(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    command: str,
    action: str,
    concurrent_command: str,
) -> None:
    state = StateManager(tmp_path)
    state.init_project(project_name="Concurrent record tests")
    local = LocalRecords(state)
    value = "First record"
    if action == "publish":
        value = local.add(command, value)["id"]
        api = Mock()
        api.request.return_value = {"id": "web-record"}
        monkeypatch.setattr(f"omnix_cli.cli.commands.{command}._api", lambda _workspace: api)

    context = get_context("spawn")
    started = context.Event()
    read = context.Event()
    contender = context.Process(
        target=add_concurrent_record, args=(tmp_path, concurrent_command, started, read)
    )
    replace = Path.replace

    def replace_with_competing_writer(source: Path, destination: Path) -> Path:
        if destination == local.path:
            # The first command has read and prepared its update. A competing
            # command can only read that same snapshot if the update isn't locked.
            contender.start()
            assert started.wait(10), "Concurrent command did not start"
            read.wait(1)
        return replace(source, destination)

    monkeypatch.setattr(Path, "replace", replace_with_competing_writer)
    try:
        result = runner.invoke(app, [command, action, value, "-w", str(tmp_path)])
        assert result.exit_code == 0, result.exception
        assert ("Published" if action == "publish" else "Saved local") in result.stdout
        contender.join(10)
        assert contender.exitcode == 0
    finally:
        if contender.is_alive():
            contender.terminate()
            contender.join()
        contender.close()

    saved = local.read()
    assert [record["title"] for record in saved[command]] == ["First record"]
    assert [record["title"] for record in saved[concurrent_command]] == ["Concurrent record"]
    if action == "publish":
        assert saved[command][0]["web_id"] == "web-record"
