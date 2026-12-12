"""Exercise release selection and checksum checks without external downloads."""

from __future__ import annotations

import hashlib
import os
import platform
import subprocess
import tarfile
from pathlib import Path

import pytest

RELEASES = "https://github.com/Omnix-hq/Omnix-CLI/releases"
MIRROR = "https://mirror.example.test/omnix"
INSTALLER = Path(__file__).resolve().parents[3] / "packaging" / "install.sh"
TARGETS = {
    ("Darwin", "arm64"): "macos-aarch64",
    ("Darwin", "aarch64"): "macos-aarch64",
    ("Linux", "x86_64"): "linux-x86_64",
    ("Linux", "amd64"): "linux-x86_64",
}
TARGET = TARGETS.get((platform.system(), platform.machine()))
pytestmark = pytest.mark.skipif(TARGET is None, reason="Requires a supported POSIX target")


@pytest.mark.parametrize("scenario", ["moving-latest", "bad-digest", "mirror"])
def test_installer_fetches_a_consistent_release(tmp_path: Path, scenario: str) -> None:
    asset = f"omnix-{TARGET}.tar.gz"
    fixtures = tmp_path / "fixtures"
    fixtures.mkdir()
    bundle = fixtures / "bundle"
    bundle.mkdir()
    (bundle / "omnix").write_text("#!/bin/sh\nprintf '%s\\n' 'selected release'\n")
    (bundle / "requirements.txt").touch()
    (bundle / "omnix_fixture.whl").touch()
    members = sorted(bundle.iterdir())
    (bundle / "SHA256SUMS").write_text(
        "".join(
            f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n" for path in members
        )
    )
    with tarfile.open(fixtures / asset, "w:gz") as archive:
        for path in sorted(bundle.iterdir()):
            archive.add(path, arcname=path.name)
    digest = hashlib.sha256((fixtures / asset).read_bytes()).hexdigest()
    (fixtures / "matching").write_text(f"{digest}  {asset}\n")
    (fixtures / "different").write_text(f"{'0' * 64}  {asset}\n")

    tools = tmp_path / "tools"
    tools.mkdir()
    curl = tools / "curl"
    curl.write_text(
        """#!/bin/sh
set -eu
while [ "$#" -gt 0 ]; do
    case "$1" in
        -o|--output) shift; output=$1 ;;
        -w|--write-out) shift ;;
        https://*) url=$1 ;;
    esac
    shift
done
printf '%s\n' "$url" >> "$REQUEST_LOG"
case "$url" in
    */releases/latest) printf '%s' "${url%/latest}/tag/v0.2.0" ;;
    */releases/latest/download/SHA256SUMS) cp "$FIXTURES/different" "$output" ;;
    */SHA256SUMS) cp "$FIXTURES/$CHECKSUM_FILE" "$output" ;;
    */omnix-*.tar.gz) cp "$FIXTURES/${url##*/}" "$output" ;;
    *) exit 1 ;;
esac
"""
    )
    curl.chmod(0o755)
    python = tools / "python-fixture"
    python.write_text(
        """#!/bin/sh
set -eu
test "$1" = -m && test "$2" = venv
mkdir -p "$3/bin"
printf '#!/bin/sh\nexit 0\n' > "$3/bin/python"
chmod +x "$3/bin/python"
"""
    )
    python.chmod(0o755)

    data = tmp_path / "data"
    previous_runtime = data / "omnix" / "bin" / "omnix"
    previous_runtime.parent.mkdir(parents=True)
    previous_runtime.write_bytes(b"previous runtime\n")
    bin_dir = tmp_path / "bin"
    request_log = tmp_path / "requests.txt"
    env = {
        "PATH": f"{tools}{os.pathsep}{os.defpath}",
        "HOME": str(tmp_path),
        "OMNIX_INSTALL_PYTHON": str(python),
        "OMNIX_DATA_HOME": str(data),
        "OMNIX_BIN_DIR": str(bin_dir),
        "REQUEST_LOG": str(request_log),
        "FIXTURES": str(fixtures),
        "CHECKSUM_FILE": "different" if scenario == "bad-digest" else "matching",
    }
    if scenario == "mirror":
        env["OMNIX_RELEASE_BASE_URL"] = MIRROR

    result = subprocess.run(
        ["sh", str(INSTALLER)], env=env, capture_output=True, text=True, timeout=10
    )

    if scenario == "bad-digest":
        assert result.returncode != 0
        assert previous_runtime.read_bytes() == b"previous runtime\n"
        assert not (bin_dir / "omnix").exists()
    else:
        assert result.returncode == 0, result.stdout + result.stderr
        assert subprocess.check_output([bin_dir / "omnix"], env=env, text=True, timeout=5) == (
            "selected release\n"
        )
    assert not list(data.glob("omnix-install-*"))
    base = MIRROR if scenario == "mirror" else f"{RELEASES}/download/v0.2.0"
    lookup = [] if scenario == "mirror" else [f"{RELEASES}/latest"]
    expected_requests = [*lookup, f"{base}/{asset}", f"{base}/SHA256SUMS"]
    assert request_log.read_text().splitlines() == expected_requests
