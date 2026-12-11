from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from omnix_cli.cli.commands import tasks as task_commands
from omnix_cli.cli.main import app
from omnix_cli.core.settings import Settings
from omnix_cli.core.state_manager import StateManager
from omnix_cli.integrations.omnix_auth import OmnixAuthError
from omnix_cli.providers.registry import ProviderRegistry
from omnix_cli.schemas.tasks import AgentRole, TaskAssignedAgent, TaskPlan
from tests.test_planner_agent import (
    MockPlannerProvider,
    _crm_blueprint,
    _crm_task_plan_payload,
    _task,
)

runner = CliRunner()


def test_plan_command_runs_configured_provider_and_persists_tasks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state_manager = StateManager(tmp_path)
    state_manager.init_project(project_name="CRM")
    state_manager.save_blueprint(_crm_blueprint())
    state_manager.save_models(
        state_manager.load_models().with_assignment(
            AgentRole.PLANNER,
            provider="mock",
            model="planner-model",
        )
    )
    MockPlannerProvider.response = json.dumps(_crm_task_plan_payload())
    registry = ProviderRegistry(settings=Settings())
    registry.register("mock", MockPlannerProvider)
    monkeypatch.setattr(
        "omnix_cli.agents.planner.agent.build_default_provider_registry",
        lambda settings: registry,
    )

    result = runner.invoke(app, ["plan", "--workspace", str(tmp_path)])

    assert result.exit_code == 0
    assert "Tasks Generated: 4" in result.stdout
    assert "Database: 1" in result.stdout
    assert "Backend: 1" in result.stdout
    task_plan = state_manager.load_tasks()
    assert len(task_plan.tasks) == 4


def test_tasks_command_displays_persisted_task_plan(tmp_path: Path) -> None:
    state_manager = StateManager(tmp_path)
    state_manager.init_project(project_name="CRM")
    state_manager.save_tasks(
        TaskPlan(
            tasks=[
                _task("task_001", "Create Contact Schema", TaskAssignedAgent.DATABASE),
                _task(
                    "task_002",
                    "Create Contact API",
                    TaskAssignedAgent.BACKEND,
                    dependencies=["task_001"],
                ),
            ]
        )
    )

    result = runner.invoke(app, ["tasks", "--workspace", str(tmp_path)])

    assert result.exit_code == 0
    assert "[HIGH] [PENDING] Create Contact Schema [task_001]" in result.stdout
    assert "Agent: database" in result.stdout
    assert "[HIGH] [PENDING] Create Contact API [task_002]" in result.stdout
    assert "Depends On: Create Contact Schema" in result.stdout


@pytest.mark.parametrize(
    ("scenario", "expected_status", "expected_requests"),
    [
        ("empty", "fetched", ["/status", "/tasks"]),
        ("unavailable", "failed", ["/status", "/tasks"]),
        ("unlinked", "skipped", ["/status"]),
        ("signed_out", "skipped", ["/status"]),
    ],
)
def test_tasks_json_reports_web_fetch_status(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    scenario: str,
    expected_status: str,
    expected_requests: list[str],
) -> None:
    StateManager(tmp_path).init_project(project_name="CRM")
    assert runner.invoke(app, ["tasks", "add", "Local task", "-w", str(tmp_path)]).exit_code == 0
    requests = []

    class FakeApi:
        closed = False

        def request(self, method: str, path: str) -> dict[str, bool] | list[dict[str, str]]:
            assert method == "GET"
            requests.append(path)
            if path == "/status":
                if scenario == "signed_out":
                    raise OmnixAuthError("Not logged in. Run `omnix login` first.")
                return {"linked": scenario != "unlinked"}
            assert path == "/tasks"
            if scenario == "unavailable":
                raise OmnixAuthError("Service unavailable", status_code=503)
            return []

        def close(self) -> None:
            self.closed = True

    fake_api = FakeApi()
    monkeypatch.setattr(task_commands, "_api", lambda workspace: fake_api)

    result = runner.invoke(app, ["tasks", "--workspace", str(tmp_path), "--json"])

    assert result.exit_code == 0
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    assert payload["web_tasks_status"] == expected_status
    assert payload["web_tasks"] == []
    assert payload["local_tasks"][0]["title"] == "Local task"
    assert requests == expected_requests
    assert fake_api.closed


def test_tasks_command_can_print_json(tmp_path: Path) -> None:
    state_manager = StateManager(tmp_path)
    state_manager.init_project(project_name="CRM")
    state_manager.save_tasks(
        TaskPlan(
            tasks=[
                _task("task_001", "Create Contact Schema", TaskAssignedAgent.DATABASE)
            ]
        )
    )

    result = runner.invoke(app, ["tasks", "--workspace", str(tmp_path), "--json"])

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["tasks"][0]["id"] == "task_001"
    assert payload["tasks"][0]["assigned_agent"] == "database"


@pytest.mark.parametrize("title", ["", "   "])
def test_tasks_add_rejects_blank_title_without_creating_record_file(
    tmp_path: Path, title: str
) -> None:
    StateManager(tmp_path).init_project(project_name="CRM")

    result = runner.invoke(app, ["tasks", "add", title, "--workspace", str(tmp_path)])

    assert result.exit_code != 0
    assert "Task title is required." in result.output
    assert not (tmp_path / ".project" / "cli_records.json").exists()


def test_tasks_add_saves_valid_title(tmp_path: Path) -> None:
    StateManager(tmp_path).init_project(project_name="CRM")

    result = runner.invoke(app, ["tasks", "add", "Write docs", "--workspace", str(tmp_path)])

    assert result.exit_code == 0, result.output
    assert "Saved local task" in result.output
    assert "Write docs" in result.output
    records = (tmp_path / ".project" / "cli_records.json").read_text(encoding="utf-8")
    assert '"title": "Write docs"' in records
