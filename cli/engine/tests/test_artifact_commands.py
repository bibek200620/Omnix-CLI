"""Tests for artifact CLI commands."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from omnix_cli.cli.main import app
from omnix_cli.core.state_manager import StateManager
from omnix_cli.schemas.artifacts import Artifact, ArtifactType

runner = CliRunner()


def test_artifacts_list_empty(tmp_path: Path) -> None:
    _initialized_project(tmp_path)
    result = runner.invoke(app, ["artifacts", "-w", str(tmp_path)])
    assert result.exit_code == 0
    assert "No artifacts found." in result.stdout


def test_artifacts_list_with_content(tmp_path: Path) -> None:
    state_manager = _initialized_project(tmp_path)
    artifact = Artifact(
        id="art_001",
        task_id="task_001",
        agent="frontend",
        title="Test Artifact",
        artifact_type=ArtifactType.FRONTEND_COMPONENT,
        content="some content",
    )
    state_manager.save_artifact(artifact)

    result = runner.invoke(app, ["artifacts", "-w", str(tmp_path)])
    assert result.exit_code == 0
    assert "art_001" in result.stdout
    assert "Test Artifact" in result.stdout
    assert "frontend" in result.stdout


def test_artifacts_json_lists_every_artifact(tmp_path: Path) -> None:
    state_manager = _initialized_project(tmp_path)
    state_manager.save_artifact(
        Artifact(
            id="art_001",
            task_id="task_001",
            agent="frontend",
            title="Login page – café ☕",
            artifact_type=ArtifactType.FRONTEND_PAGE,
            content="some content",
        )
    )
    state_manager.save_artifact(
        Artifact(
            id="art_002",
            task_id="task_002",
            agent="backend",
            title="API design",
            artifact_type=ArtifactType.API_DESIGN,
            content="other content",
        )
    )

    result = runner.invoke(app, ["artifacts", "--json", "-w", str(tmp_path)])

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert isinstance(payload, list)
    by_id = {item["id"]: item for item in payload}
    assert by_id == {
        "art_001": {
            "id": "art_001",
            "title": "Login page – café ☕",
            "task_id": "task_001",
            "agent": "frontend",
            "artifact_type": "frontend_page",
        },
        "art_002": {
            "id": "art_002",
            "title": "API design",
            "task_id": "task_002",
            "agent": "backend",
            "artifact_type": "api_design",
        },
    }


def test_artifacts_json_empty_workspace_prints_empty_array(tmp_path: Path) -> None:
    _initialized_project(tmp_path)
    result = runner.invoke(app, ["artifacts", "--json", "-w", str(tmp_path)])
    assert result.exit_code == 0
    assert json.loads(result.stdout) == []


@pytest.mark.parametrize("bad_content", ["{not valid json", '{"id": "broken"}'])
def test_artifacts_json_fails_on_a_malformed_artifact_file(
    tmp_path: Path, bad_content: str
) -> None:
    state_manager = _initialized_project(tmp_path)
    state_manager.save_artifact(_artifact("art_001"))
    (state_manager.artifacts_dir / "broken.json").write_text(bad_content, encoding="utf-8")

    result = runner.invoke(app, ["artifacts", "--json", "-w", str(tmp_path)])

    assert result.exit_code == 1
    assert result.stdout == ""
    assert "broken.json" in result.stderr


def test_artifacts_table_still_skips_a_malformed_artifact_file(tmp_path: Path) -> None:
    state_manager = _initialized_project(tmp_path)
    state_manager.save_artifact(_artifact("art_001"))
    (state_manager.artifacts_dir / "broken.json").write_text("{not valid json", encoding="utf-8")

    result = runner.invoke(app, ["artifacts", "-w", str(tmp_path)])

    assert result.exit_code == 0
    assert "art_001" in result.stdout
    assert "skipped 1" in result.stderr
    assert "{not valid json" not in result.stderr


def test_artifacts_corrupt_only_directory_differs_from_empty(tmp_path: Path) -> None:
    state_manager = _initialized_project(tmp_path)
    (state_manager.artifacts_dir / "broken.json").write_text("{not valid json", encoding="utf-8")

    result = runner.invoke(app, ["artifacts", "-w", str(tmp_path)])

    assert result.exit_code == 0
    assert "No artifacts found." not in result.stdout
    assert "No readable artifacts found." in result.stdout
    assert "skipped 1" in result.stderr
    assert "{not valid json" not in result.stderr


def test_artifacts_json_skips_warning_on_stderr(tmp_path: Path) -> None:
    state_manager = _initialized_project(tmp_path)
    state_manager.save_artifact(_artifact("art_001"))
    (state_manager.artifacts_dir / "broken.json").write_text("{not valid json", encoding="utf-8")

    result = runner.invoke(app, ["artifacts", "--json", "-w", str(tmp_path)])

    assert result.exit_code == 1
    assert result.stdout == ""
    assert "skipped" not in result.stderr


def test_artifact_view(tmp_path: Path) -> None:
    state_manager = _initialized_project(tmp_path)
    artifact = Artifact(
        id="art_001",
        task_id="task_001",
        agent="frontend",
        title="Test Artifact",
        description="Detailed description",
        artifact_type=ArtifactType.FRONTEND_COMPONENT,
        content="export const Test = () => <div>Test</div>;",
        metadata={"key": "value"}
    )
    state_manager.save_artifact(artifact)

    result = runner.invoke(app, ["artifact", "art_001", "-w", str(tmp_path)])
    assert result.exit_code == 0
    assert "Artifact: Test Artifact" in result.stdout
    assert "ID:           art_001" in result.stdout
    assert "Detailed description" in result.stdout
    assert ' "key": "value"' in result.stdout
    assert "export const Test" in result.stdout


def test_artifact_view_not_found(tmp_path: Path) -> None:
    _initialized_project(tmp_path)
    result = runner.invoke(app, ["artifact", "missing", "-w", str(tmp_path)])
    assert result.exit_code == 1
    assert "Artifact 'missing' not found." in result.stderr
    assert "Run `omnix artifacts --workspace" in result.stderr
    assert str(tmp_path) in result.stderr
    assert "to list available IDs." in result.stderr


def test_artifact_view_not_found_hint_in_current_workspace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _initialized_project(tmp_path)
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["artifact", "missing"])
    assert result.exit_code == 1
    assert "Artifact 'missing' not found." in result.stderr
    assert "Run `omnix artifacts` in this workspace to list available IDs." in result.stderr
    assert "--workspace" not in result.stderr


def test_artifact_view_not_found_hint_quotes_workspace_path(tmp_path: Path) -> None:
    workspace = tmp_path / "my project"
    workspace.mkdir()
    _initialized_project(workspace)
    result = runner.invoke(app, ["artifact", "missing", "-w", str(workspace)])
    assert result.exit_code == 1
    assert f"omnix artifacts --workspace '{workspace}'" in result.stderr


def _initialized_project(tmp_path: Path) -> StateManager:
    state_manager = StateManager(tmp_path)
    state_manager.init_project(project_name="Test")
    return state_manager


def _artifact(artifact_id: str) -> Artifact:
    return Artifact(
        id=artifact_id,
        task_id="task_001",
        agent="frontend",
        title="Test Artifact",
        artifact_type=ArtifactType.FRONTEND_COMPONENT,
        content="some content",
    )
