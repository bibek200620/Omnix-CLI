"""List and create local tasks, with explicit publishing to an Omnix workspace."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Any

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
from omnix_cli.schemas.tasks import TaskDefinition, TaskPlan


def tasks_command(
    action: Annotated[str | None, typer.Argument(help="Optional action: add or publish.")] = None,
    value: Annotated[str | None, typer.Argument(help="Task title or local task ID.")] = None,
    description: Annotated[str, typer.Option("--description", help="Task description.")] = "",
    output_json: Annotated[
        bool, typer.Option("--json", help="Print local and web tasks as JSON.")
    ] = False,
    workspace: Annotated[Path, typer.Option("--workspace", "-w", file_okay=False)] = Path("."),
) -> None:
    """Show local and linked Omnix tasks; create locally or publish explicitly."""
    state = StateManager(workspace)
    local = LocalRecords(state)
    if action is None:
        _list_tasks(state, local, workspace, output_json)
        return
    if action == "add" and value is not None:
        if not value.strip():
            raise typer.BadParameter("Task title is required.")
        try:
            record = local.add("tasks", value, description)
        except OmnixError as exc:
            _fail(exc)
        typer.echo(f"Saved local task {record['id']}: {record['title']}")
        return
    if action == "publish" and value:
        found_record = local.find("tasks", value)
        if found_record is None:
            raise typer.BadParameter("Task ID was not found in this project.")
        client = _api(workspace)
        try:
            response = client.request(
                "POST",
                "/tasks",
                {
                    "title": found_record["title"],
                    "description": found_record.get("description") or None,
                    "status": "idea",
                    "client_nonce": found_record["id"],
                },
            )
        except (OmnixAuthError, OmnixError) as exc:
            _fail(exc)
        finally:
            client.close()
        web_id = response.get("id")
        try:
            local.set_web_id("tasks", value, web_id)
        except OmnixError as exc:
            _fail(exc)
        typer.echo(f"Published task {found_record['title']} to Omnix ({web_id}).")
        return
    raise typer.BadParameter("Use `tasks`, `tasks add TITLE`, or `tasks publish ID`.")


def _list_tasks(
    state: StateManager, local: LocalRecords, workspace: Path, output_json: bool
) -> None:
    try:
        plan = state.load_tasks()
        local_tasks = local.read()["tasks"]
    except OmnixError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(1) from exc
    remote: list[dict[str, Any]] = []
    web_tasks_status = "skipped"
    client: OmnixApi | None = None
    try:
        client = _api(workspace)
        status = client.request("GET", "/status")
        if status.get("linked"):
            remote = client.request("GET", "/tasks")
            web_tasks_status = "fetched"
        elif not output_json:
            typer.echo("Web tasks: link this project with `omnix link`.")
    except (OmnixAuthError, OmnixError) as exc:
        signed_out = (
            isinstance(exc, OmnixAuthError)
            and exc.status_code is None
            and str(exc).startswith("Not logged in")
        )
        if not signed_out:
            web_tasks_status = "failed"
        if output_json:
            pass
        elif isinstance(exc, OmnixAuthError) and exc.status_code == 404:
            typer.secho(
                "Web tasks are not available from this Omnix API version yet. "
                "Deploy the latest Omnix backend to enable CLI workspace records.",
                fg=typer.colors.YELLOW,
                err=True,
            )
        elif "Not logged in" not in str(exc):
            typer.secho(f"Could not load Omnix tasks: {exc}", fg=typer.colors.YELLOW, err=True)
        else:
            typer.echo("Web tasks: sign in with `omnix login` to load linked workspace records.")
    finally:
        if client:
            client.close()
    if output_json:
        payload = plan.model_dump(mode="json")
        payload["local_tasks"] = local_tasks
        payload["web_tasks"] = remote
        payload["web_tasks_status"] = web_tasks_status
        typer.echo(json.dumps(payload, indent=2))
        return
    typer.echo("Project Task Plan")
    typer.echo(_format_tasks(plan))
    typer.echo("Local CLI Tasks")
    for item in local_tasks:
        typer.echo(
            f"* {item['title']} [{item['id']}]"
            + (f" — {item['description']}" if item.get("description") else "")
        )
    typer.echo("Omnix Web Tasks")
    for item in remote:
        typer.echo(f"* [{item.get('status', 'idea')}] {item.get('title', 'Untitled')}")


def _format_tasks(task_plan: TaskPlan) -> str:
    if not task_plan.tasks:
        return "None"
    title_by_id = {task.id: task.title for task in task_plan.tasks}
    return "\n\n".join(_format_task(task, title_by_id) for task in task_plan.tasks)


def _format_task(task: TaskDefinition, title_by_id: dict[str, str]) -> str:
    lines = [
        f"[{task.priority.value.upper()}] [{task.status.value.upper()}] {task.title}",
        f"Agent: {task.assigned_agent.value}",
    ]
    if task.dependencies:
        dependencies = ", ".join(title_by_id.get(item, item) for item in task.dependencies)
        lines.append(f"Depends On: {dependencies}")
    lines.append(f"Blueprint: {task.blueprint_reference}")
    return "\n".join(lines)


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
