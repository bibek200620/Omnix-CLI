# Configure providers by role

Run these commands inside an initialized workspace (`omnix init`), or add
`--workspace "path/to/workspace"` after each subcommand. Model assignments belong
to that workspace; credentials come from the environment or a `.env` file in the
directory where you run Omnix. Keep real keys out of version control and logs.

## Choose a provider and model

These are the five providers registered by the Python engine. Replace
`YOUR_MODEL_ID` with a model available to your provider account. The examples
each replace the `master` assignment; choose the row for your provider.

Only `openai` currently implements live requests. The other four names are
registered placeholders: configuration works, but ping checks the key and then
reports that live generation is not implemented. Adding a key cannot enable
those adapters yet.

| Provider name | Credential variable | Local configuration command |
| --- | --- | --- |
| `openai` | `OPENAI_API_KEY` | `omnix config --set "master=openai:YOUR_MODEL_ID"` |
| `anthropic` | `ANTHROPIC_API_KEY` | `omnix config --set "master=anthropic:YOUR_MODEL_ID"` |
| `google` | `GOOGLE_API_KEY` | `omnix config --set "master=google:YOUR_MODEL_ID"` |
| `openrouter` | `OPENROUTER_API_KEY` | `omnix config --set "master=openrouter:YOUR_MODEL_ID"` |
| `deepseek` | `DEEPSEEK_API_KEY` | `omnix config --set "master=deepseek:YOUR_MODEL_ID"` |

Set the matching variable before starting Omnix. For example, in Bash or Zsh:

```sh
export OPENAI_API_KEY="YOUR_API_KEY"
```

In PowerShell:

```powershell
$env:OPENAI_API_KEY = "YOUR_API_KEY"
```

Alternatively, put `OPENAI_API_KEY=YOUR_API_KEY` in your local `.env` file.
Use the variable from the table for other providers. These are placeholders,
not working credentials. Environment variables take precedence over `.env`.

The assignment syntax is `role=provider:model`. Roles are `master`, `planner`,
`architect`, `frontend`, `backend`, `database`, `routing`, `integration`, `qa`,
and `repair`. Assign each role that your workflow uses. Repeat `--set`
to configure several roles in one invocation:

```sh
omnix config --set "master=openai:YOUR_MODEL_ID" --set "planner=openai:YOUR_MODEL_ID"
omnix models
omnix models --json
```

`config` writes local model assignments. `models` displays those assignments,
including the provider and model for each role; it does not fetch a provider's
model catalog. Neither command contacts a provider or verifies credentials.
Use the explicit `provider:model` form: setting only `role=model` does not
configure a provider for an unconfigured role.

## Verify a role

For a role configured with `openai`, after replacing the placeholders with your
own credentials and model, run:

```sh
omnix ping master
```

**This sends a generation request to the configured provider and can incur
usage charges.** It is not a local health check. Success prints the role,
provider, model, and provider response. Check another role by passing its name.
`omnix ping --help` only displays local command help.

## Troubleshoot locally first

1. Run `omnix models` in the intended workspace. If `.project` is missing,
   initialize a new workspace or select an existing one with `--workspace`.
2. If a role shows `<unset>`, set both its provider and model using the table.
   Role names are lowercase. A model-only assignment is insufficient for ping.
3. Check the credential variable's spelling and that it is set in the shell
   that launches Omnix. Check `.env` in the current directory, even when using
   `--workspace`. Do not paste keys into issue reports.
4. For an unknown provider, use a registered name from the table. Omnix accepts
   the assignment locally before resolving the provider during a request.
5. After local checks, use `ping` only when ready to send a request. For OpenAI
   HTTP 401 or 403, check `OPENAI_API_KEY` and its access to the assigned model.
   For HTTP 404, check the model ID in `omnix models` and the endpoint. For HTTP
   429, check quota or wait for the rate limit to reset. For a connection error,
   check connectivity and `OPENAI_BASE_URL` before retrying. A "live generation
   is not implemented" error means the selected adapter is still a placeholder.

For OpenAI-compatible endpoints, `OPENAI_BASE_URL` defaults to
`https://api.openai.com/v1`; the adapter appends `/responses`. A custom endpoint
must support that API. This setting does not change the other four adapters.
`PROVIDER_TIMEOUT_SECONDS` is a positive timeout in seconds (default `30`).

Provider credentials are separate from linking an Omnix account for workspace
features. See the [README walkthrough](../README.md#set-up-a-provider) for the
next steps after configuring a role.
