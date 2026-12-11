<div align="center">
  <img src="docs/assets/omnix-logo.png" width="216" height="108" alt="Blue watercolor OX logo for Omnix CLI" />

# Omnix CLI

Turn a software goal into an architecture, a task plan, generated artifacts,
and a quality report from your terminal.

[![Latest release](https://img.shields.io/github/v/release/bibek200620/Omnix-CLI)](https://github.com/bibek200620/Omnix-CLI/releases/latest) [![CLI checks](https://github.com/bibek200620/Omnix-CLI/actions/workflows/cli-checks.yml/badge.svg?branch=main)](https://github.com/bibek200620/Omnix-CLI/actions/workflows/cli-checks.yml) [![MIT license](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

[Install](#install) · [Quickstart](#start-a-workspace) · [Commands](#command-guide) · [Workflow](#how-omnix-handles-work) · [Contribute](CONTRIBUTING.md) · [Website](https://www.omni-x.co.in/cli)

</div>

## Part of the Omnix ecosystem

Omnix CLI runs AI-assisted engineering workflows locally. Link it to the [hosted Omnix workspace](https://www.omni-x.co.in/) to publish selected tasks and decisions. You can also launch it from [Omnix App](https://github.com/bibek200620/Omnix-App) in a paired [Omux](https://github.com/bibek200620/omux) terminal on your Mac. [Explore the Omnix ecosystem](https://www.omni-x.co.in/ecosystem).

![Omnix CLI welcome screen with the blue OX logo in a fresh workspace](docs/assets/omnix-welcome.png)

## Install

The native package supports **macOS on Apple silicon** and **Linux x86-64**
(Ubuntu 22.04 baseline). Install Python 3.12+, `curl`, and `shasum` or
`sha256sum`. The installer fetches the matching archive, verifies its checksum,
and installs its Python dependencies in an isolated environment.

```sh
curl -fL https://github.com/bibek200620/Omnix-CLI/releases/latest/download/install.sh -o omnix-install.sh
sh omnix-install.sh
omnix --version
```

The launcher is installed in `~/.local/bin`. See the
[packaging guide](packaging/README.md) for PATH, upgrade, uninstall, and
artifact verification. The release also includes a Python engine wheel and
source archive for environments that manage the engine separately.

### Build from source

```sh
git clone https://github.com/bibek200620/Omnix-CLI.git
cd Omnix-CLI
uv sync --project cli/engine --frozen
cargo build --locked --release --manifest-path cli/terminal/Cargo.toml
./cli/terminal/target/release/omnix --version
```

Use [uv](https://docs.astral.sh/uv/getting-started/installation/) and stable
[Rust](https://www.rust-lang.org/tools/install) for the source build.

## Start a workspace

Try Omnix in a new temporary folder first. This runs right after installation
with no provider credentials, and everything stays in the folder `mktemp -d`
creates. The commands are chained with `&&`, so nothing runs outside that
folder if a step fails:

```sh
demo="$(mktemp -d)" \
  && cd "$demo" \
  && omnix init --project-name CafeDemo --description "Try Omnix locally" \
  && omnix blueprint \
  && omnix models \
  && omnix
```

`omnix blueprint` shows the sample project name and description, so you can
confirm local state works before setting anything up. `omnix models` lists the
model roles with `provider: <unset>`: model-backed commands stay off until you
configure a provider, which is expected at this point.

### Open an existing workspace from its parent directory

You do not have to `cd` into a project before using it. This disposable example creates a folder whose name contains a space, initializes its local state, and then reads that state while you remain in the parent directory:

```sh
mkdir -p "Calculator Project"
omnix init --workspace "./Calculator Project" --project-name "Calculator" --description "A small calculator"
pwd
ls -la "./Calculator Project/.project"
omnix memory --workspace "./Calculator Project"
```

`pwd` still shows the parent directory. The `init` output names the selected `.project` directory, and `memory` displays the goals, decisions, conversations, and known issues saved there. These commands use local workspace data and do not need provider credentials. For a workspace that is already initialized, skip the `mkdir` and `init` lines and run the remaining commands from its parent directory.

Before reinitializing an existing workspace, see [what `omnix init --force` resets and how to back up and restore it](docs/reset-workspace.md).

Inside the terminal, type `/` to find commands. Use the arrow keys to select a
command, Enter or Tab to insert it, and Enter to run it. Type a normal message
to talk to the Master Agent. In the native prompt, Left and Right move by whole
characters, and Backspace and Delete remove them whole, including accented
letters and joined emoji. Use `omnix tui --plain` for a linear transcript.

<details>
<summary>See command discovery and workspace setup in the running app</summary>

![Slash-command catalog showing init, config, chat, architect, blueprint, models, ping, and memory](docs/assets/omnix-commands.png)

![Omnix running the init command successfully and creating local project state](docs/assets/omnix-init.png)

These captures were recorded from the native release binary in a disposable
workspace. [Capture instructions](docs/assets/README.md).

</details>

### Set up a provider

The rest of this walkthrough makes provider requests. Model-backed commands
require provider credentials and a model for each role they use. For example,
set `OPENAI_API_KEY` in your environment or local `.env`, then configure Master
with a model available to your account:

```sh
omnix config --set "master=openai:<your-model-id>"
omnix ping master
omnix chat "Help me define the first milestone for this project."
```

`ping` and `chat` contact the configured provider. Use `omnix models` to see
role assignments and `omnix config --help` for configuration options. Linking an
Omnix account is a separate setup step for workspace features.

See [Configure providers by role](docs/providers.md) for each registered
provider's key variable, current adapter support, and local troubleshooting.

## How Omnix handles work

```mermaid
flowchart LR
    User[Developer] --> TUI[Rust terminal UI]
    User --> CLI[Scriptable commands]
    TUI <-->|JSON Lines bridge| Engine[Python engine]
    CLI --> Engine
    Engine --> Master[Master chat]
    Engine --> Workflow[Engineering workflows]
    Master --> State[(Local .project state)]
    Workflow --> State
    Master --> Provider[Configured model providers]
    Workflow --> Provider
```

The terminal derives its slash catalog from registered Python commands. The
engine validates and stores workspace state under `.project/`, including
blueprints, task history, generated artifacts, and conversations. Master chat uses
that context to discuss and record project goals and decisions. To run the
engineering pipeline, use explicit workflow commands.

If `omnix goals` has no active goals to show, it suggests a chat command to record one.

```mermaid
flowchart TD
    Goal[Build goal] --> Architecture[Generate architecture blueprint]
    Architecture --> Plan[Plan tasks and dependencies]
    Plan --> Workers[Run ready frontend, backend, database, and routing tasks]
    Workers --> Integrate[Integrate saved artifacts]
    Integrate --> QA[Evaluate quality and gaps]
    QA --> Pass{Quality threshold met?}
    Pass -->|Yes| Report[Save build report]
    Pass -->|No, repair cycles remain| Repair[Generate repair plan and artifacts]
    Repair --> QA
    Pass -->|No, repair limit reached| Report
```

Independent ready tasks can run in parallel. QA produces a model-assisted
evaluation. Generated artifacts and reports are saved for review before you
apply changes or run your application's tests.

## Command guide

| Task | Commands |
| --- | --- |
| Start and configure a workspace | `omnix init`, `omnix config`, `omnix models`, `omnix ping ROLE` |
| Discuss or inspect project context | `omnix chat "message"`, `omnix memory`, `omnix goals`, `omnix decisions` |
| Create and inspect architecture | `omnix architect`, `omnix blueprint` |
| Plan and run engineering tasks | `omnix plan`, `omnix tasks`, `omnix execute TASK_ID`, `omnix execute-all`, `omnix execution` |
| Integrate and inspect outputs | `omnix integrate`, `omnix integration`, `omnix artifacts`, [`omnix artifacts --json`](docs/artifact-json.md), `omnix artifact ARTIFACT_ID` |
| Check quality and repair issues | `omnix qa`, `omnix quality`, `omnix repair`, `omnix repairs` |
| Run the complete pipeline | `omnix build "goal"`, `omnix build-status`, `omnix builds` |
| Use a linked Omnix workspace | `omnix login`, `omnix link`, `omnix status`, `omnix issues list`, `omnix sessions history` |
| Manage a terminal conversation | `/new`, `/resume`, `/context`, `/changes`, `/exit` |

Run `omnix COMMAND --help` for flags and examples. The
[terminal reference](cli/engine/docs/TUI.md) covers shortcuts and the
[Omnix integration contract](cli/engine/docs/omnix-integration-v1.md) covers linked
workspaces, GitHub issues, and publishing tasks and decisions.
If `omnix tasks` or `omnix decisions` reports malformed local records, the
error names `.project/cli_records.json` and leaves it unchanged for recovery.
If `omnix build` or `omnix builds` reports a history error, check the permissions
on `.project/build/build_history.json` or restore a valid copy before retrying.
Per-run reports remain under `.project/build/build_runs/`.

## Repository and support

The CLI has one command, `omnix`. For contributions, choose the area that owns the behavior.

| Path | Contents |
| --- | --- |
| [cli/engine](cli/engine/) | Python engine, provider adapters, bridge, project state, and tests |
| [cli/terminal](cli/terminal/) | Native Rust terminal UI and unified launcher |
| [packaging/](packaging/) | Platform archives, installer, and install verification |

Read the [architecture notes](docs/architecture.md) and
[contribution guide](CONTRIBUTING.md). Contributor pull requests to `main`
require maintainer approval. Thank you to the
[contributors](https://github.com/bibek200620/Omnix-CLI/blob/contributor-credits/CONTRIBUTORS.md)
who have helped improve Omnix CLI. Report problems in
[GitHub Issues](https://github.com/bibek200620/Omnix-CLI/issues) or follow the
[security policy](SECURITY.md) for private reports. The project uses the
[MIT license](LICENSE).
