"""List and create local decisions, with explicit publishing to Omnix."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from omnix_cli.core.exceptions import OmnixError
from omnix_cli.core.local_records import LocalRecords
from omnix_cli.core.state_manager import StateManager
from omnix_cli.integrations.omnix_auth import (
    CredentialStore,
    OmnixApi,
    OmnixAuthError,
    project_id_for,
)
from omnix_cli.memory.memory_manager import MemoryManager


def decisions_command(
    action: Annotated[str | None, typer.Argument(help="Optional action: add or publish.")] = None,
    value: Annotated[
        str | None, typer.Argument(help="Decision title or local decision ID.")
    ] = None,
    description: Annotated[str, typer.Option("--description", help="Decision rationale.")] = "",
    workspace: Annotated[Path, typer.Option("--workspace", "-w", file_okay=False)] = Path("."),
) -> None:
    """Show local decisions and linked Omnix decisions; create locally or publish explicitly."""
    state = StateManager(workspace)
    local = LocalRecords(state)
    if action is None:
        _list_decisions(state, local, workspace)
        return
    if action == "add" and value is not None:
        if not value.strip():
            raise typer.BadParameter("Decision title is required.")
        try:
            record = local.add("decisions", value, description)
        except OmnixError as exc:
            _fail(exc)
        typer.echo(f"Saved local decision {record['id']}: {record['title']}")
        return
    if action == "publish" and value:
        found_record = local.find("decisions", value)
        if found_record is None:
            raise typer.BadParameter("Decision ID was not found in this project.")
        client = _api(workspace)
        try:
            response = client.request(
                "POST",
                "/decisions",
                {
                    "title": found_record["title"],
                    "decision_reason": found_record.get("description") or None,
                    "status": "accepted",
                    "client_nonce": found_record["id"],
                },
            )
        except (OmnixAuthError, OmnixError) as exc:
            _fail(exc)
        finally:
            client.close()
        web_id = response.get("id")
        try:
            local.set_web_id("decisions", value, web_id)
        except OmnixError as exc:
            _fail(exc)
        typer.echo(f"Published decision {found_record['title']} to Omnix ({web_id}).")
        return
    raise typer.BadParameter("Use `decisions`, `decisions add TITLE`, or `decisions publish ID`.")


def _list_decisions(state: StateManager, local: LocalRecords, workspace: Path) -> None:
    try:
        memory = MemoryManager(state).load_memory()
        local_decisions = local.read()["decisions"]
    except OmnixError as exc:
        _fail(exc)
    decisions = [
        {
            "title": item.title,
            "description": item.rationale,
            "id": item.id,
            "source": "project memory",
        }
        for item in memory.decisions
    ]
    decisions.extend(
        {"title": item.title, "description": item.rationale, "id": "", "source": "project memory"}
        for item in memory.architectural_decisions
    )
    decisions.extend({**item, "source": "local"} for item in local_decisions)
    typer.echo("Project Decisions")
    for item in decisions:
        identity = f" [local {item['id']}]" if item["source"] == "local" else ""
        typer.echo(f"* {item['title']}{identity}")
    try:
        client = _api(workspace)
        try:
            status = client.request("GET", "/status")
            if not status.get("linked"):
                typer.echo("Web decisions: link this project with `omnix link`.")
                return
            remote = client.request("GET", "/decisions")
            typer.echo("Omnix Web Decisions")
            for item in remote:
                typer.echo(
                    f"* [web] {item.get('title', 'Untitled')} ({item.get('status', 'proposed')})"
                )
        finally:
            client.close()
    except (OmnixAuthError, OmnixError) as exc:
        if "Not logged in" in str(exc):
            typer.echo(
                "Web decisions: sign in with `omnix login` to load linked workspace records."
            )
        elif isinstance(exc, OmnixAuthError) and exc.status_code == 404:
            typer.secho(
                "Web decisions are not available from this Omnix API version yet. "
                "Deploy the latest Omnix backend to enable CLI workspace records.",
                fg=typer.colors.YELLOW,
                err=True,
            )
        else:
            typer.secho(f"Could not load Omnix decisions: {exc}", fg=typer.colors.YELLOW, err=True)


def _api(workspace: Path) -> OmnixApi:
    _, project_id = project_id_for(workspace)
    return OmnixApi(project_id, store=CredentialStore())


def _fail(error: Exception) -> None:
    message = (
        str(error)
        if isinstance(error, (OmnixAuthError, OmnixError))
        else "Omnix CLI request failed."
    )
    typer.secho(message, fg=typer.colors.RED, err=True)
    raise typer.Exit(1) from error
