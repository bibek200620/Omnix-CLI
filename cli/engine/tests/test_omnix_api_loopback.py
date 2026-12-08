from __future__ import annotations

import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from typer.testing import CliRunner

from omnix_cli.cli.commands import issues
from omnix_cli.cli.main import app
from omnix_cli.integrations.omnix_auth import API_PREFIX, OmnixApi

SYNTHETIC_PROJECT_ID = "loopback-fixture-project"
SYNTHETIC_ACCESS_TOKEN = "loopback-fixture-access-token"
SYNTHETIC_REFRESH_TOKEN = "loopback-fixture-refresh-token"
FIXTURE_ISSUE = {
    "id": "0560d22c-4047-4c33-b30c-dce343a522eb",
    "state": "open",
    "repository_full_name": "acme/app",
    "issue_number": 14,
    "title": "Keep issue context",
    "html_url": "https://github.com/acme/app/issues/14",
    "links": [],
}


class FixtureCredentialStore:
    """In-memory credential store holding only synthetic fixture credentials."""

    def __init__(self) -> None:
        self.credentials: dict[str, Any] = {
            "device_id": "loopback-fixture-device",
            "access_token": SYNTHETIC_ACCESS_TOKEN,
            "refresh_token": SYNTHETIC_REFRESH_TOKEN,
            "access_expires_at": time.time() + 3600,
            "refresh_expires_at": time.time() + 7200,
            "scopes": [],
        }

    def read(self, project_id: str) -> dict[str, Any] | None:
        return dict(self.credentials)

    def write(self, project_id: str, credentials: dict[str, Any]) -> None:
        self.credentials = dict(credentials)

    def delete(self, project_id: str) -> None:
        self.credentials = {}


class LoopbackHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.server.recorded.append(  # type: ignore[attr-defined]
            (
                self.command,
                self.path,
                self.headers.get("Authorization"),
            )
        )
        body = json.dumps([FIXTURE_ISSUE]).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        # Silence the default stderr logging so test output contains no tokens.
        pass


@pytest.fixture
def loopback_api(monkeypatch: pytest.MonkeyPatch):
    """Run the real OmnixApi client against a loopback-only HTTP fixture.

    The server binds a dynamically assigned port on 127.0.0.1, uses synthetic
    credentials held in memory, and needs no network access beyond loopback.
    A fixture-scoped NO_PROXY override keeps httpx from sending the request
    through an environment proxy (HTTP_PROXY and friends), which would leave
    loopback.
    """
    loopback_hosts = "127.0.0.1,localhost"
    existing_no_proxy = os.environ.get("NO_PROXY") or os.environ.get("no_proxy")
    if existing_no_proxy:
        loopback_hosts = f"{loopback_hosts},{existing_no_proxy}"
    monkeypatch.setenv("NO_PROXY", loopback_hosts)
    monkeypatch.setenv("no_proxy", loopback_hosts)

    server = ThreadingHTTPServer(("127.0.0.1", 0), LoopbackHandler)
    server.recorded = []  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    store = FixtureCredentialStore()
    client = OmnixApi(
        SYNTHETIC_PROJECT_ID,
        store=store,  # type: ignore[arg-type]
        api_url=f"http://127.0.0.1:{server.server_address[1]}",
    )
    yield SimpleNamespace(client=client, server=server, store=store)
    client.close()
    server.shutdown()
    thread.join(timeout=5)
    server.server_close()


def test_real_client_sends_expected_method_and_path(loopback_api) -> None:
    result = loopback_api.client.request("GET", "/github/issues?state=all")

    assert result == [FIXTURE_ISSUE]
    assert loopback_api.server.recorded == [
        ("GET", f"{API_PREFIX}/github/issues?state=all", f"Bearer {SYNTHETIC_ACCESS_TOKEN}")
    ]


def test_issues_list_through_real_client_against_loopback(
    loopback_api, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(issues, "_api", lambda workspace: loopback_api.client)

    result = CliRunner().invoke(app, ["issues", "list", "--workspace", str(tmp_path)])

    assert result.exit_code == 0, result.output
    assert "acme/app #14: Keep issue context" in result.output
    assert loopback_api.server.recorded[0][0:2] == (
        "GET",
        f"{API_PREFIX}/github/issues?state=all",
    )
