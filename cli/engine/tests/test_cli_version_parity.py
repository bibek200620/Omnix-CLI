from __future__ import annotations

import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[3] / "packaging" / "check_cli_version_parity.py"


def _write_manifests(root: Path, engine: str, native: str) -> None:
    (root / "cli/engine").mkdir(parents=True)
    (root / "cli/terminal").mkdir(parents=True)
    (root / "cli/engine/pyproject.toml").write_text(
        f'[project]\nname = "engine"\nversion = "{engine}"\n',
        encoding="utf-8",
    )
    (root / "cli/terminal/Cargo.toml").write_text(
        f'[package]\nname = "native"\nversion = "{native}"\n',
        encoding="utf-8",
    )


def _run(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--root", str(root), *args],
        check=False,
        capture_output=True,
        text=True,
    )


def test_matching_versions_pass_without_release_tag(tmp_path: Path) -> None:
    _write_manifests(tmp_path, "0.2.0", "0.2.0")

    result = _run(tmp_path)

    assert result.returncode == 0
    assert "Python engine=0.2.0" in result.stdout
    assert "native CLI=0.2.0" in result.stdout


def test_mismatched_versions_fail_and_report_both_values(tmp_path: Path) -> None:
    _write_manifests(tmp_path, "0.2.1", "0.2.0")

    result = _run(tmp_path)

    assert result.returncode == 1
    assert "Python engine=0.2.1" in result.stderr
    assert "native CLI=0.2.0" in result.stderr


def test_matching_release_tag_passes(tmp_path: Path) -> None:
    _write_manifests(tmp_path, "0.2.0", "0.2.0")

    result = _run(tmp_path, "--release-tag", "v0.2.0")

    assert result.returncode == 0


def test_mismatched_release_tag_fails_with_versions(tmp_path: Path) -> None:
    _write_manifests(tmp_path, "0.2.0", "0.2.0")

    result = _run(tmp_path, "--release-tag", "v0.1.9")

    assert result.returncode == 1
    assert "tag=v0.1.9" in result.stderr
    assert "Python engine=0.2.0" in result.stderr
    assert "native CLI=0.2.0" in result.stderr
