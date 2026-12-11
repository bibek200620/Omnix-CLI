# Linux arm64 dependency and launcher qualification

This report covers the locked Python install and native launcher build for
[issue #82](https://github.com/bibek200620/Omnix-CLI/issues/82), part of the
[Linux arm64 release work](https://github.com/bibek200620/Omnix-CLI/issues/2).

## Environment

- Omnix CLI 0.2.0 at source commit `ec67f29d407a650e49f430176d339cb6fc6e1b94`.
- Ubuntu 22.04.5 LTS with kernel `6.8.0-1073-azure` on a GitHub-hosted
  `ubuntu-22.04-arm` runner. Both the kernel and Python reported `aarch64`.
- CPython 3.12.16, uv 0.11.22, and Rust 1.100.1 with host
  `aarch64-unknown-linux-gnu`.
- The qualification workflow adds only the test definition to the source
  commit. [Native qualification log](https://github.com/nikhi20-900/Omnix-CLI/actions/runs/48859216984)

## Reproduce

Use a clean checkout on Ubuntu 22.04 arm64 with CPython 3.12, uv 0.11.22,
and stable Rust with rustfmt. From the repository root, build the wheel and
install the production requirements into a fresh environment.

```sh
test "$(uname -m)" = aarch64
python -c 'import platform; assert platform.machine() == "aarch64"'

uv build --wheel --out-dir dist cli/engine
uv export --directory cli/engine --locked --no-dev --no-emit-project \
  --format requirements.txt --output-file ../../dist/requirements.txt
python -m venv cli/engine/.venv
cli/engine/.venv/bin/python -m pip install --require-hashes -r dist/requirements.txt
cli/engine/.venv/bin/python -m pip install --no-deps dist/*.whl
cli/engine/.venv/bin/python -m pip check
```

Build the Rust launcher using the committed Cargo lockfile. Run it against the
wheel-installed engine.

```sh
cargo +stable fmt --manifest-path cli/terminal/Cargo.toml --check
cargo +stable test --locked --manifest-path cli/terminal/Cargo.toml
cargo +stable build --locked --release --manifest-path cli/terminal/Cargo.toml
file cli/terminal/target/release/omnix
export OMNIX_PYTHON="$PWD/cli/engine/.venv/bin/python"
cli/terminal/target/release/omnix --version
cli/terminal/target/release/omnix --help
```

Use a separate environment for Python test dependencies so the native PTY tests
can exercise the wheel from the production install.

```sh
export OMNIX_NATIVE_BINARY="$PWD/cli/terminal/target/release/omnix"
UV_PROJECT_ENVIRONMENT="$(mktemp -d)" \
  uv run --directory cli/engine --frozen --extra dev pytest -q -rs --tb=short
```

## Results

| Check | Native arm64 result |
| --- | --- |
| Production engine install | The exported requirements installed with `pip --require-hashes`, the Omnix wheel installed into the same venv, and `pip check` reported no broken requirements. The install selected arm64 wheels for cffi, cryptography, pydantic-core, PyYAML, and wcwidth. |
| Rust launcher build | The locked release build succeeded. `file` identified the binary as a 64-bit ARM aarch64 ELF executable. |
| Launcher smoke checks | `omnix --version` printed `0.2.0` and `omnix --help` displayed the command list. Both exited with status 0. |
| Test suites | 19 Rust tests and 290 Python tests passed, including the native PTY tests. Two Windows-specific Python tests were skipped. |

The run used the existing `uv.lock` and `Cargo.lock` without changes.

The release archive and its install, upgrade, and uninstall lifecycle are
tracked by [#83](https://github.com/bibek200620/Omnix-CLI/issues/83).
Release integration and platform documentation are tracked by
[#84](https://github.com/bibek200620/Omnix-CLI/issues/84).
