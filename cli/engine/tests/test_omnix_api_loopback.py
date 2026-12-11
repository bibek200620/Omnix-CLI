from __future__ import annotations

import copy
import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from typer.testing import CliRunner

from omnix_cli.cli.commands import issues
from omnix_cli.cli.main import app
from omnix_cli.integrations.omnix_auth import API_PREFIX, OmnixApi

SYNTHETIC_PROJECT_ID = "loopback-fixture-project"
SYNTHETIC_ACCESS_TOKEN = "loopback-fixture-access-token"
SYNTHETIC_REFRESH_TOKEN = "loopback-fixture-refresh-token"
SYNTHETIC_WORKSPACE_TASK_ID = "loopback-fixture-task-001"
FIXTURE_ISSUE = {
    "id": "0560d22c-4047-4c33-b30c-dce343a522eb",
    "state": "open",
    "repository_full_name": "acme/app",
    "issue_number": 14,
    "title": "Keep issue context",
    "html_url": "https://github.com/acme/app/issues/14",
    "links": [],
}
OTHER_REPO_ISSUE = {
    "id": "9b09b7d5-7d6f-4a1a-9c2f-2f5b6f4b7f42",
    "state": "closed",
    "repository_full_name": "acme/notes",
    "issue_number": 3,
    "title": "Archive old notebooks",
    "html_url": "https://github.com/acme/notes/issues/3",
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
    """Serve synthetic issues and record every request the real client makes."""

    def _record(self, body: dict[str, Any] | None = None) -> None:
        self.server.recorded.append(  # type: ignore[attr-defined]
            (
                self.command,
                self.path,
                self.headers.get("Authorization"),
                body,
            )
        )

    def _respond(self, status: int, payload: Any) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _issues(self) -> list[dict[str, Any]]:
        return self.server.issues  # type: ignore[attr-defined]

    def _reject_issue_request(self) -> bool:
        error_status = self.server.issue_error_status  # type: ignore[attr-defined]
        if error_status is None:
            return False
        self._respond(error_status, {"detail": f"fixture error: {SYNTHETIC_ACCESS_TOKEN}"})
        return True

    def do_GET(self) -> None:
        self._record()
        parsed = urlparse(self.path)
        if parsed.path == f"{API_PREFIX}/status":
            self._respond(200, {"linked": self.server.linked})  # type: ignore[attr-defined]
            return
        if self._reject_issue_request():
            return
        params = parse_qs(parsed.query)
        repository = params.get("repository", [None])[0]
        state = params.get("state", ["all"])[0]
        rows = [
            issue
            for issue in self._issues()
            if (repository is None or issue["repository_full_name"] == repository)
            and (state == "all" or issue["state"] == state)
        ]
        self._respond(200, rows)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        params = parse_qs(parsed.query)
        length = int(self.headers.get("Content-Length") or 0)
        payload = json.loads(self.rfile.read(length)) if length else None
        self._record(payload)
        if self._reject_issue_request():
            return
        if parsed.path.endswith("/github/sync"):
            repository = params.get("repository", [None])[0]
            synced = sum(
                1 for issue in self._issues() if issue["repository_full_name"] == repository
            )
            self._respond(200, {"synced": synced})
            return
        prefix = "/github/issues/"
        if prefix in parsed.path and parsed.path.endswith("/links"):
            issue_id = parsed.path.split(prefix, 1)[1][: -len("/links")]
            for issue in self._issues():
                if issue["id"] == issue_id:
                    link = {
                        "linked_type": payload["linked_type"],
                        "linked_id": payload["linked_id"],
                    }
                    issue["links"].append(link)
                    self._respond(200, link)
                    return
            self._respond(404, {"detail": "issue not found"})
            return
        self._respond(404, {"detail": "not found"})

    def log_message(self, format: str, *args: Any) -> None:
        # Silence the default stderr logging so test output contains no tokens.
        pass


@pytest.fixture
def loopback_api(monkeypatch: pytest.MonkeyPatch):
    """Run the real OmnixApi client against a loopback-only HTTP fixture.

    The server binds a dynamically assigned port on 127.0.0.1, uses synthetic
    credentials held in memory, and needs no network access beyond loopback.
    Disable environment proxies for this fixture. Its only endpoint is loopback.
    """
    monkeypatch.setenv("NO_PROXY", "*")
    monkeypatch.setenv("no_proxy", "*")

    server = ThreadingHTTPServer(("127.0.0.1", 0), LoopbackHandler)
    server.recorded = []  # type: ignore[attr-defined]
    server.issues = copy.deepcopy([FIXTURE_ISSUE, OTHER_REPO_ISSUE])  # type: ignore[attr-defined]
    server.linked = True  # type: ignore[attr-defined]
    server.issue_error_status = None  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    store = FixtureCredentialStore()
    api_url = f"http://127.0.0.1:{server.server_address[1]}"
    client = OmnixApi(
        SYNTHETIC_PROJECT_ID,
        store=store,  # type: ignore[arg-type]
        api_url=api_url,
    )
    yield SimpleNamespace(client=client, server=server, store=store, api_url=api_url)
    client.close()
    server.shutdown()
    thread.join(timeout=5)
    server.server_close()


def test_real_client_sends_expected_method_and_path(loopback_api) -> None:
    result = loopback_api.client.request("GET", "/github/issues?state=all")

    assert result == [FIXTURE_ISSUE, OTHER_REPO_ISSUE]
    assert loopback_api.server.recorded == [
        ("GET", f"{API_PREFIX}/github/issues?state=all", f"Bearer {SYNTHETIC_ACCESS_TOKEN}", None)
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


@pytest.mark.parametrize(
    ("linked", "status_code", "message"),
    [
        pytest.param(
            False, 409, "Run `omnix link` from this project's directory and retry.", id="unlinked"
        ),
        pytest.param(True, 503, "Try again when the Omnix service is available.", id="unavailable"),
        pytest.param(True, 409, "Omnix rejected the request (HTTP 409).", id="linked-conflict"),
    ],
)
@pytest.mark.parametrize(
    ("args", "method", "endpoint"),
    [
        pytest.param(["list"], "GET", "/github/issues?state=all", id="list"),
        pytest.param(
            ["sync", "acme/app"], "POST", "/github/sync?repository=acme%2Fapp&state=all", id="sync"
        ),
        pytest.param(
            [
                "link",
                FIXTURE_ISSUE["id"],
                "--type",
                "task",
                "--target-id",
                SYNTHETIC_WORKSPACE_TASK_ID,
            ],
            "POST",
            f"/github/issues/{FIXTURE_ISSUE['id']}/links",
            id="link",
        ),
    ],
)
def test_issue_failures_report_safe_recovery_steps(
    loopback_api,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    linked: bool,
    status_code: int,
    message: str,
    args: list[str],
    method: str,
    endpoint: str,
) -> None:
    loopback_api.server.linked = linked
    loopback_api.server.issue_error_status = status_code
    monkeypatch.setattr(issues, "_api", lambda workspace: loopback_api.client)

    result = CliRunner().invoke(app, ["issues", *args, "--workspace", str(tmp_path)])

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert message in result.stderr
    assert not result.stdout
    assert "Traceback" not in result.output
    assert SYNTHETIC_ACCESS_TOKEN not in result.output
    assert SYNTHETIC_REFRESH_TOKEN not in result.output
    expected_requests = [(method, f"{API_PREFIX}{endpoint}")]
    if status_code == 409:
        expected_requests.append(("GET", f"{API_PREFIX}/status"))
    assert [request[:2] for request in loopback_api.server.recorded] == expected_requests


def test_sync_targets_requested_repository_and_state(
    loopback_api, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(issues, "_api", lambda workspace: loopback_api.client)

    result = CliRunner().invoke(
        app,
        ["issues", "sync", "acme/app", "--state", "open", "--workspace", str(tmp_path)],
    )

    assert result.exit_code == 0, result.output
    assert "Synced 1 GitHub issues from acme/app." in result.output
    assert loopback_api.server.recorded == [
        (
            "POST",
            f"{API_PREFIX}/github/sync?repository=acme%2Fapp&state=open",
            f"Bearer {SYNTHETIC_ACCESS_TOKEN}",
            {},
        )
    ]


def test_filtered_listing_excludes_other_repository(
    loopback_api, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(issues, "_api", lambda workspace: loopback_api.client)

    result = CliRunner().invoke(
        app, ["issues", "list", "-r", "acme/app", "--workspace", str(tmp_path)]
    )

    assert result.exit_code == 0, result.output
    assert "acme/app #14: Keep issue context" in result.output
    assert f"Issue ID: {FIXTURE_ISSUE['id']}" in result.output
    assert "acme/notes" not in result.output
    assert loopback_api.server.recorded[0][0:2] == (
        "GET",
        f"{API_PREFIX}/github/issues?state=all&repository=acme%2Fapp",
    )


def test_link_then_listing_shows_workspace_task(
    loopback_api, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Each CLI command builds and closes its own client, so hand out a fresh one
    # per invocation, all pointed at the same fixture server.
    def fresh_client(workspace: Path) -> OmnixApi:
        return OmnixApi(
            SYNTHETIC_PROJECT_ID,
            store=loopback_api.store,  # type: ignore[arg-type]
            api_url=loopback_api.api_url,
        )

    monkeypatch.setattr(issues, "_api", fresh_client)
    runner = CliRunner()

    linked = runner.invoke(
        app,
        [
            "issues",
            "link",
            FIXTURE_ISSUE["id"],
            "--type",
            "task",
            "--target-id",
            SYNTHETIC_WORKSPACE_TASK_ID,
            "--workspace",
            str(tmp_path),
        ],
    )

    assert linked.exit_code == 0, linked.output
    assert f"Linked GitHub issue to task {SYNTHETIC_WORKSPACE_TASK_ID}." in linked.output
    assert loopback_api.server.recorded[0][0:2] == (
        "POST",
        f"{API_PREFIX}/github/issues/{FIXTURE_ISSUE['id']}/links",
    )
    assert loopback_api.server.recorded[0][3] == {
        "linked_type": "task",
        "linked_id": SYNTHETIC_WORKSPACE_TASK_ID,
    }

    listed = runner.invoke(app, ["issues", "list", "--workspace", str(tmp_path)])

    assert listed.exit_code == 0, listed.output
    assert f"linked task:{SYNTHETIC_WORKSPACE_TASK_ID}" in listed.output


def test_sync_list_link_journey_on_one_fixture(
    loopback_api, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def fresh_client(workspace: Path) -> OmnixApi:
        return OmnixApi(
            SYNTHETIC_PROJECT_ID,
            store=loopback_api.store,  # type: ignore[arg-type]
            api_url=loopback_api.api_url,
        )

    monkeypatch.setattr(issues, "_api", fresh_client)
    runner = CliRunner()
    workspace = str(tmp_path)

    synced = runner.invoke(
        app, ["issues", "sync", "acme/app", "--state", "open", "--workspace", workspace]
    )
    assert synced.exit_code == 0, synced.output
    assert "Synced 1 GitHub issues from acme/app." in synced.output

    listed = runner.invoke(app, ["issues", "list", "-r", "acme/app", "--workspace", workspace])
    assert listed.exit_code == 0, listed.output
    assert "acme/notes" not in listed.output
    issue_ids = re.findall(r"Issue ID: (\S+)", listed.output)
    assert issue_ids == [FIXTURE_ISSUE["id"]]

    linked = runner.invoke(
        app,
        [
            "issues",
            "link",
            issue_ids[0],
            "--type",
            "task",
            "--target-id",
            SYNTHETIC_WORKSPACE_TASK_ID,
            "--workspace",
            workspace,
        ],
    )
    assert linked.exit_code == 0, linked.output

    relisted = runner.invoke(app, ["issues", "list", "-r", "acme/app", "--workspace", workspace])
    assert relisted.exit_code == 0, relisted.output
    assert f"linked task:{SYNTHETIC_WORKSPACE_TASK_ID}" in relisted.output
    assert [request[0:2] for request in loopback_api.server.recorded] == [
        ("POST", f"{API_PREFIX}/github/sync?repository=acme%2Fapp&state=open"),
        ("GET", f"{API_PREFIX}/github/issues?state=all&repository=acme%2Fapp"),
        ("POST", f"{API_PREFIX}/github/issues/{issue_ids[0]}/links"),
        ("GET", f"{API_PREFIX}/github/issues?state=all&repository=acme%2Fapp"),
    ]
    assert loopback_api.server.recorded[2][3] == {
        "linked_type": "task",
        "linked_id": SYNTHETIC_WORKSPACE_TASK_ID,
    }
