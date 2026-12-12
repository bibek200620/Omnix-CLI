"""Validate that the Python engine and native CLI versions agree."""

from __future__ import annotations

import argparse
import sys
import tomllib
from pathlib import Path


def read_cli_versions(root: Path) -> tuple[str, str]:
    """Read the engine and native package versions from their manifests."""
    engine_manifest = tomllib.loads(
        (root / "cli/engine/pyproject.toml").read_text(encoding="utf-8")
    )
    native_manifest = tomllib.loads(
        (root / "cli/terminal/Cargo.toml").read_text(encoding="utf-8")
    )
    return (
        engine_manifest["project"]["version"],
        native_manifest["package"]["version"],
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Repository root containing cli/engine and cli/terminal.",
    )
    parser.add_argument(
        "--release-tag",
        help="Optional release tag; when supplied it must be v<engine-version>.",
    )
    args = parser.parse_args()

    try:
        engine_version, native_version = read_cli_versions(args.root)
    except (OSError, KeyError, tomllib.TOMLDecodeError) as exc:
        print(f"Could not read CLI version manifests: {exc}", file=sys.stderr)
        return 1

    if engine_version != native_version:
        print(
            "CLI version mismatch: "
            f"Python engine={engine_version}, native CLI={native_version}.",
            file=sys.stderr,
        )
        return 1

    if args.release_tag and args.release_tag != f"v{engine_version}":
        print(
            "Release tag mismatch: "
            f"tag={args.release_tag}, Python engine={engine_version}, "
            f"native CLI={native_version}; expected v{engine_version}.",
            file=sys.stderr,
        )
        return 1

    print(
        f"CLI versions match: Python engine={engine_version}, "
        f"native CLI={native_version}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
