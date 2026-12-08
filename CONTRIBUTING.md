# Contributing to Omnix

Review the [Code of Conduct](CODE_OF_CONDUCT.md) and use the
[issue tracker](https://github.com/bibek200620/Omnix-CLI/issues) for bugs and ideas.
For vulnerabilities, follow the [security policy](SECURITY.md).

## Find your area

- Change commands, providers, project state, or orchestration in [the Python engine](cli/engine/).
- Change the terminal layout, keyboard shortcuts, or native launcher in [the Rust terminal](cli/terminal/).
- Change installs, upgrades, or release bundles in [packaging](packaging/).
- Update the README and [docs](docs/) when user-facing behavior changes.

The website lives in the separate `omnix_extra_pages` checkout.

## Set up a checkout

Install Python 3.12+, [uv](https://docs.astral.sh/uv/getting-started/installation/),
and [Rust](https://www.rust-lang.org/tools/install). Fork the repository, clone
your fork, and create a branch from current `main`.

```sh
uv sync --project cli/engine --frozen --extra dev
(cd cli/engine && uv run --frozen ruff check omnix_cli tests)
(cd cli/engine && uv run --frozen mypy omnix_cli)
(cd cli/engine && uv run --frozen pytest -q)
cargo fmt --manifest-path cli/terminal/Cargo.toml --check
cargo test --locked --manifest-path cli/terminal/Cargo.toml
```

The test suite uses fake providers and temporary workspaces. Add focused coverage
for behavior changes. For terminal changes, include the terminal, platform, size,
and screenshots or a transcript when relevant. For installer or packaging
changes, use the [packaging guide](packaging/README.md).

## Open a pull request

Keep each PR focused, link the issue, summarize user-facing changes, and record
the checks you ran. Describe any effect on stored workspace data, provider calls,
or credentials. Push to your topic branch and open the PR against `main`.
GitHub automatically requests a review from the maintainer when the PR is ready
for review. Contributor PRs require one approving review before merge. Address
review feedback and check the results of any GitHub Actions runs on your PR.

The CLI package workflow runs the Linux smoke test on pull requests. It runs
both Linux and macOS smoke tests on matching updates to `main` and on manual
runs. The release workflow also verifies both native packages before upload.

## Contributor credits

The [contributor credits](https://github.com/bibek200620/Omnix-CLI/blob/contributor-credits/CONTRIBUTORS.md)
thank contributors for their first and later merged PRs and show each person's
total. The workflow recounts PRs merged into `main`, excluding the designated
maintainer accounts, bots, and earlier automated credit updates.

When `main` updates, GitHub Actions publishes the list to the `contributor-credits`
branch using its built-in `GITHUB_TOKEN`. To refresh it manually, run **Update
contributor credits** from the repository's **Actions** tab with `main` selected.

## Maintainer release checklist

1. Confirm the package version in `cli/engine/pyproject.toml` and the native version in
   `cli/terminal/Cargo.toml`, and update their lockfiles when the versions change.
2. Merge the reviewed release commit into `main`.
3. Create a draft GitHub Release targeting the exact commit with tag `v<version>`.
4. Dispatch **CLI release artifacts** on `main` with that tag. Check the workflow,
   assets, and checksums. Then publish the draft.

See the [architecture](docs/architecture.md), [packaging guide](packaging/README.md),
and [GitHub release documentation](https://docs.github.com/en/repositories/releasing-projects-on-github/managing-releases-in-a-repository).
