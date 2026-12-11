# Omnix CLI startup and local command latency

Baseline for [issue #78](https://github.com/bibek200620/Omnix-CLI/issues/78).

## Reproduce

From the repository root on Linux x86-64 or macOS Apple silicon, use Python 3.12,
uv, and a stable Rust toolchain. Record the toolchain in the build description.

```sh
uv sync --project cli/engine --python 3.12 --frozen --extra dev
cargo build --locked --release --manifest-path cli/terminal/Cargo.toml
uv run --directory cli/engine --frozen --extra dev \
  python tests/benchmark_terminal_latency.py \
  --binary ../terminal/target/release/omnix --trials 20 \
  --build "locked release build ($(rustc --version)); uv frozen editable engine"
```

The script creates a temporary home and initializes a fresh Calculator workspace
with `omnix init --project-name Calculator`. It selects the same Python
interpreter for the launcher and direct invocations, and passes a small
environment without provider credentials. The fixture and environment are reused
across trials and deleted at the end.

Each standalone command starts a fresh process. The timer covers launch through
exit, including capture of stdout. Before measuring, the script runs each
command once and checks that the launcher and `python -m omnix_cli.cli.main`
produce identical bytes with exit status 0. The script rechecks stdout and
status for every timed invocation and reverses command order on alternate trials.

Each TUI trial opens a new native process in a 120 × 48 pseudo-terminal. The
script sends `/` after seeing the header and measures launch to the first
rendered catalog containing `/blueprint`. It dismisses the catalog, inserts
`/blueprint`, and times the final Enter to the first rendered blueprint heading
and Calculator project name. It waits for success before submitting the same
command again in that session. The timer ends at the first matching screen
before the PTY helper finishes draining output. Each row reports the median and
nearest-rank p95 over 20 samples.

## Linux x86-64

Omnix 0.2.0 at `ec67f29d407a650e49f430176d339cb6fc6e1b94`. Linux 6.18.64 with
glibc 2.41 on a hosted AMD EPYC 9V45 environment. CPython 3.12.16, Rust 1.100.1,
locked release build and frozen editable engine install.

| Scenario | Median (ms) | p95 (ms) | n |
| --- | ---: | ---: | ---: |
| `omnix --version` | 236.90 | 273.42 | 20 |
| Direct engine `--version` | 236.71 | 269.70 | 20 |
| `omnix models` | 242.75 | 273.84 | 20 |
| Direct engine `models` | 237.42 | 280.41 | 20 |
| `omnix blueprint` | 239.81 | 277.06 | 20 |
| Direct engine `blueprint` | 233.03 | 263.40 | 20 |
| Python process only | 15.60 | 19.32 | 20 |
| Python process with CLI module import | 220.03 | 247.12 | 20 |
| Version-only Python prototype | 15.53 | 17.26 | 20 |
| Models read and validation in process | 0.12 | 0.16 | 20 |
| Blueprint read and validation in process | 0.06 | 0.15 | 20 |
| Native TUI launch to slash catalog | 250.57 | 272.67 | 20 |
| First TUI `/blueprint` submission to output | 242.95 | 303.08 | 20 |
| Repeated TUI `/blueprint` submission to output | 243.07 | 303.38 | 20 |

## macOS Apple silicon

Omnix 0.2.0 at `afb15f7585feae2764542198015a480a53a7d89b`. The GitHub-hosted
`macos-15` runner used the `macos-15-arm64` image `20261207.0585.1` and reported
an Apple M1 (Virtual) CPU on macOS 15.8.3 (build `24H241`), `arm64`.

The benchmark used CPython 3.12.10, uv 0.11.22, and
`rustc 1.100.1 (20ddd0171 2026-11-25)` from the stable `aarch64-apple-darwin`
toolchain. The native launcher was built with `cargo +stable build --locked --release`
and the editable Python engine used `uv sync --frozen --extra dev`.
The benchmark used 20 trials per scenario.
[Successful Apple silicon benchmark job (attempt 3)](https://github.com/nikhi20-900/Omnix-CLI/actions/runs/48854843709/job/150271928112)

| Scenario | Median (ms) | p95 (ms) | n |
| --- | ---: | ---: | ---: |
| omnix --version | 420.80 | 515.90 | 20 |
| direct engine --version | 410.63 | 881.52 | 20 |
| omnix models | 440.80 | 567.56 | 20 |
| direct engine models | 406.20 | 514.68 | 20 |
| omnix blueprint | 399.16 | 535.60 | 20 |
| direct engine blueprint | 397.40 | 513.73 | 20 |
| Python process only | 35.83 | 48.39 | 20 |
| Python process + CLI import | 396.67 | 592.58 | 20 |
| Version-only Python prototype | 38.67 | 73.26 | 20 |
| Models read + validation in process | 0.49 | 0.95 | 20 |
| Blueprint read + validation in process | 0.24 | 0.38 | 20 |
| Native TUI launch to slash catalog | 410.73 | 613.53 | 20 |
| TUI /blueprint first submission to output | 378.98 | 515.65 | 20 |
| TUI /blueprint repeated submission to output | 374.03 | 560.71 | 20 |

## What the measurements show

The CLI import graph is the largest measured contributor on Linux. A Python
process running `pass` took 15.60 ms at the median. Adding
`import omnix_cli.cli.main` brought that to 220.03 ms before running a command.
The native launcher and direct invocation had similar medians and p95s.
The warmed `StateManager` reads include JSON decoding and validation and
each took less than 1 ms at the median. The bridge imports the CLI command graph
when it builds the slash catalog, and starts a new child for each `/blueprint`
submission. Running the same command again in an open terminal yielded a
similar median.

The version prototype ran `python -c 'from omnix_cli import __version__; print(__version__)'`
in the same interpreter and environment. It printed the same `0.2.0\n` and
exited with status 0, as did the original `--version` entry points. Its median
was 15.53 ms versus 236.71 ms for the direct engine and its p95 was 17.26 ms
versus 269.70 ms. This isolates the potential gain of a version-only entry point.
The prototype covers that exact invocation. A production fast path would need
to preserve the CLI's behavior for combinations of arguments and help.

The trials run after setup with warm filesystem caches and Python bytecode. They
include process scheduling, output capture, and terminal emulation where
applicable. The independent timings are comparisons rather than additive
components. In particular, the CLI import measurement excludes bridge setup,
process I/O, command dispatch, output formatting, and terminal repaint. This
small local workspace gives no estimate for larger files, cold caches, or
network commands.

## Next step

Prototype a lightweight CLI entry for `--version` and defer command imports for
`models` and `blueprint`. Re-run the same suite and evaluate both median and p95,
with the same stdout and exit codes. If repeated TUI submissions remain slow
after that change, measure an in-process read-only command in the existing Python
bridge to test whether reusing the interpreter reduces the p95.

Consider porting blueprint reads and formatting to Rust if profiling the warmed
read-only path on representative larger workspaces shows that those operations
dominate its remaining latency. Compare p95 and verify output, schema validation,
and errors on existing workspaces before adopting a port.
