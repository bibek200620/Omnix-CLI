from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

import omnix_cli.cli.commands.config as config_module
import omnix_cli.cli.commands.ping as ping_module
from omnix_cli.cli.main import app
from omnix_cli.core.settings import Settings
from omnix_cli.providers.base import BaseProvider
from omnix_cli.providers.registry import ProviderRegistry

runner = CliRunner()


class MockProvider(BaseProvider):
    @property
    def provider_name(self) -> str:
        return "mock"

    async def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        temperature: float = 0.2,
    ) -> str:
        self._validate_prompt(prompt)
        return "mock provider ready"


def test_ping_uses_role_provider_configuration(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def build_registry(settings: Settings | None = None) -> ProviderRegistry:
        registry = ProviderRegistry(settings=settings)
        registry.register("mock", MockProvider)
        return registry

    monkeypatch.setattr(config_module, "build_default_provider_registry", build_registry)
    monkeypatch.setattr(ping_module, "build_default_provider_registry", build_registry)

    assert runner.invoke(app, ["init", "--workspace", str(tmp_path)]).exit_code == 0
    configured = runner.invoke(
        app,
        [
            "config",
            "--workspace",
            str(tmp_path),
            "--set",
            "master=mock:test-model",
        ],
    )
    assert configured.exit_code == 0, configured.output

    result = runner.invoke(app, ["ping", "master", "--workspace", str(tmp_path)])

    assert result.exit_code == 0
    assert "Role: master" in result.stdout
    assert "Provider: mock" in result.stdout
    assert "Model: test-model" in result.stdout
    assert "mock provider ready" in result.stdout


def test_ping_requires_provider_and_model_configuration(tmp_path: Path) -> None:
    runner.invoke(app, ["init", "--workspace", str(tmp_path)])

    result = runner.invoke(app, ["ping", "master", "--workspace", str(tmp_path)])

    assert result.exit_code == 1
    assert "missing provider/model configuration" in result.stderr
    assert "omnix config --set role=provider:model" in result.stderr


def test_ping_rejects_an_unknown_role(tmp_path: Path) -> None:
    result = runner.invoke(app, ["ping", "unregistered-role", "--workspace", str(tmp_path)])

    assert result.exit_code == 1
    assert "Unknown role 'unregistered-role'. Allowed roles:" in result.stderr


@pytest.mark.parametrize(
    ("outcome", "message"),
    [
        pytest.param(401, "Check OPENAI_API_KEY", id="authentication"),
        pytest.param(
            404, "Run `omnix models` and check the model ID and OPENAI_BASE_URL", id="model"
        ),
        pytest.param(429, "Check your quota or wait for the rate limit to reset", id="rate-limit"),
        pytest.param(503, "Retry when the provider is available", id="outage"),
        pytest.param(None, "Check your connection and OPENAI_BASE_URL", id="connection"),
        pytest.param(200, "OpenAI returned invalid JSON", id="invalid-response"),
    ],
)
def test_openai_ping_explains_failure_and_can_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, outcome: int | None, message: str
) -> None:
    key = "synthetic-ping-key"
    url = "https://provider.example.test/v1"
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPENAI_API_KEY", key)
    monkeypatch.setenv("OPENAI_BASE_URL", url)
    requests: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if len(requests) == 1:
            if outcome is None:
                raise httpx.ConnectError(f"transport diagnostic contained {key}", request=request)
            return httpx.Response(outcome, text=f"provider diagnostic contained {key}")
        return httpx.Response(200, json={"output_text": "fixture provider ready"})

    client_type = httpx.AsyncClient

    def build_client(*, timeout: float) -> httpx.AsyncClient:
        return client_type(transport=httpx.MockTransport(respond), trust_env=False, timeout=timeout)

    monkeypatch.setattr(httpx, "AsyncClient", build_client)
    assert runner.invoke(app, ["init"]).exit_code == 0
    assert runner.invoke(app, ["config", "--set", "master=openai:fixture-model"]).exit_code == 0
    models = runner.invoke(app, ["models"])
    assert models.exit_code == 0 and "model: fixture-model" in models.stdout
    assert not requests

    failed = runner.invoke(app, ["ping", "master"])
    assert failed.exit_code == 1
    assert isinstance(failed.exception, SystemExit)
    assert message in failed.stderr
    assert key not in failed.output
    assert not failed.stdout

    retried = runner.invoke(app, ["ping", "master"])
    assert retried.exit_code == 0
    assert "fixture provider ready" in retried.stdout
    assert [request.url for request in requests] == [httpx.URL(f"{url}/responses")] * 2
