from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from omnix_cli.cli.main import app

runner = CliRunner()


def _initialize_workspace(path: Path) -> None:
    result = runner.invoke(
        app,
        ["init", "--workspace", str(path), "--project-name", "Decision tests"],
    )
    assert result.exit_code == 0, result.output


def test_add_rejects_blank_decision_title_without_creating_record_file(
    tmp_path: Path,
) -> None:
    _initialize_workspace(tmp_path)

    result = runner.invoke(
        app,
        ["decisions", "add", "   ", "--workspace", str(tmp_path)],
    )

    assert result.exit_code != 0
    assert "Decision title is required." in result.output
    assert not (tmp_path / ".project" / "cli_records.json").exists()


def test_add_saves_valid_decision_title(tmp_path: Path) -> None:
    _initialize_workspace(tmp_path)

    result = runner.invoke(
        app,
        ["decisions", "add", "Use SQLite", "--workspace", str(tmp_path)],
    )

    assert result.exit_code == 0, result.output
    assert "Saved local decision" in result.output
    assert "Use SQLite" in result.output
    records = (tmp_path / ".project" / "cli_records.json").read_text(encoding="utf-8")
    assert '"title": "Use SQLite"' in records
