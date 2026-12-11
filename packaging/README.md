# Omnix CLI packaging

The release workflow builds a Rust `omnix` frontend and a Python engine wheel into
one archive for each supported target. Downloads are attached to the
[GitHub release](https://github.com/bibek200620/Omnix-CLI/releases).

## Supported release targets

| Target | Frontend | Engine runtime |
| --- | --- | --- |
| macOS arm64 | Rust release binary | Python 3.12+ in an isolated venv |
| Linux x86_64 (Ubuntu 22.04 baseline) | Rust release binary | Python 3.12+ in an isolated venv |

Intel macOS, Linux arm64, and Windows are not release targets yet. Add a target only
after its clean-machine CI and terminal-interaction checks pass.

## Install and upgrade

The installer selects the matching release archive, verifies its SHA-256 checksum,
creates an isolated Python virtual environment, installs the engine wheel with the
dependency versions and hashes exported from `cli/engine/uv.lock`, and puts a small
`omnix` launcher in `~/.local/bin`. Python 3.12 or newer, `curl`, and a SHA-256 utility
must be available. Add `~/.local/bin` to `PATH` if the installer reports it is missing.

Install or upgrade with:

```sh
curl -fL https://github.com/bibek200620/Omnix-CLI/releases/latest/download/install.sh -o omnix-install.sh
sh omnix-install.sh
```

Running the same command again upgrades the application runtime in place. The CLI
keeps project state in each workspace's `.project/` directory and credentials in the
operating system keyring; installation does not modify either.

### `omnix: command not found` after a successful install

The installer always prints the launcher path it used, for example
`Omnix installed. Run /home/<user>/.local/bin/omnix.`, and when that directory is
missing from `PATH` it adds ``Add /home/<user>/.local/bin to PATH to run `omnix`
from any terminal.`` A shell that reports `omnix: command not found` can therefore
still have a working install; only the command lookup is failing.

First check the launcher directly, bypassing `PATH` (the default location is
`~/.local/bin/omnix`):

```sh
~/.local/bin/omnix --version
```

It prints the package version, for example `0.2.0`, when the install succeeded. If
that also fails, reinstall with the steps above; the missing-`PATH` fix below does
not apply.

When the direct check works but a bare `omnix` does not, add the launcher directory
to the current shell's `PATH`:

```sh
export PATH="$HOME/.local/bin:$PATH"
omnix --version
```

That fix lasts only for the current shell. To make it persistent, add the same
`export` line to the startup file your shell reads — run only the command for
your shell, Bash or Zsh (create the file if it does not exist):

```sh
# Bash
printf '\nexport PATH="$HOME/.local/bin:$PATH"\n' >> ~/.bashrc

# Zsh
printf '\nexport PATH="$HOME/.local/bin:$PATH"\n' >> ~/.zshrc
```

A Bash login shell — for example an `ssh` login session or a terminal configured
to start one — reads `~/.bash_profile` (or `~/.profile`) instead of `~/.bashrc`,
and may never load `~/.bashrc`. If that is your setup, put the same `export` line
in the login profile too, or make the profile source `~/.bashrc`:

```sh
# Bash login shells
printf '\nexport PATH="$HOME/.local/bin:$PATH"\n' >> ~/.bash_profile
```

Then open a new terminal and confirm the shell finds the launcher without a path:

```sh
command -v omnix
omnix --version
```

`command -v omnix` prints the launcher's full path, for example
`/home/<user>/.local/bin/omnix`, and `omnix --version` prints the version. Both
succeed exactly when the new shell picks up the startup file.

## Uninstall

After installation, remove the CLI runtime and launcher with:

```sh
sh "${XDG_DATA_HOME:-$HOME/.local/share}/omnix/uninstall.sh"
```

Uninstall removes the app runtime only. It leaves project folders, `.project/` data,
and account credentials unchanged.

## Release verification

Download the archive and `SHA256SUMS` from the same published release. These
commands use `gh release view` to resolve one release tag, then download both
files from that tag so a new release published between requests cannot mix the
archive and checksum list.

For a Mac with Apple silicon, run this in a shell with `gh`, `curl`, and
`shasum` installed:

```sh
repo=bibek200620/Omnix-CLI && \
tag=$(gh release view --repo "$repo" --json tagName --jq .tagName) && \
release="https://github.com/$repo/releases/download/$tag" && \
archive=omnix-macos-aarch64.tar.gz && \
curl -fLO "$release/$archive" && \
curl -fLO "$release/SHA256SUMS" && \
awk -v archive="$archive" '$2 == archive { print }' SHA256SUMS > "$archive.checksum" && \
test -s "$archive.checksum" && \
shasum -a 256 -c "$archive.checksum"
```

For Linux x86_64, use `sha256sum` instead:

```sh
repo=bibek200620/Omnix-CLI && \
tag=$(gh release view --repo "$repo" --json tagName --jq .tagName) && \
release="https://github.com/$repo/releases/download/$tag" && \
archive=omnix-linux-x86_64.tar.gz && \
curl -fLO "$release/$archive" && \
curl -fLO "$release/SHA256SUMS" && \
awk -v archive="$archive" '$2 == archive { print }' SHA256SUMS > "$archive.checksum" && \
test -s "$archive.checksum" && \
sha256sum -c "$archive.checksum"
```

On success, the checksum utility prints `<archive>: OK` and exits with status
zero. A changed or corrupted archive prints `FAILED` and returns a nonzero
status; stop and download both files again from the same release tag. A matching
checksum confirms the archive matches the checksum file. It does not identify
who built the archive or prove its source.

For provenance, verify the archive's GitHub build attestation when that release
has one (the release workflow publishes attestations for its archive assets):

```sh
gh attestation verify "$archive" --repo "$repo"
```

Attestation verification checks the build provenance against the repository;
it complements the checksum check and answers a different question.

Maintainers can follow the [release checklist](../CONTRIBUTING.md#maintainer-release-checklist).
The dispatch workflow builds and tests the archives on native runners, then
attaches them, the standalone Python distributions, the installer, and checksums
to the draft. CI verifies the installer lifecycle independently for pull requests.
