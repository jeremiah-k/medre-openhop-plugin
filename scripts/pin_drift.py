#!/usr/bin/env python3
"""Report material pin drift between the plugin's exact pins and PyPI.

The canary workflow (.github/workflows/pin-drift.yml) runs this script
weekly. It reads the exact ``==`` pins from pyproject.toml, asks the
PyPI JSON API for each package's releases, and classifies the lag:

  * a pin that no longer resolves on the index, or one that trails a
    release by a minor version or more, exits 1 with one ``::error``
    annotation per pin;
  * patch-level lag is reported in the job summary and exits 0 --
    during active work the plugin is usually only patch-level behind,
    and Renovate already proposes those bumps;
  * an unreachable or unparsable index exits 2, so an incomplete check
    never reads as "no drift".

The check only reports: nothing is ever mutated, opened or pushed.
Scheduled runs stay quiet about current pins; ``--verbose`` (the
workflow_dispatch path) prints every pin regardless of verdict.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tomllib
import urllib.error
import urllib.request
from pathlib import Path

PYPI_URL = "https://pypi.org/pypi/{package}/json"


class IndexMiss(Exception):
    """The package is not on the PyPI index."""


def pinned_versions(pyproject_text: bytes) -> dict[str, str]:
    """The exact ``==`` pins declared under ``project.dependencies``."""
    project = tomllib.loads(pyproject_text.decode("utf-8"))
    pins: dict[str, str] = {}
    for requirement in project["project"]["dependencies"]:
        name, sep, version = requirement.partition("==")
        if sep:
            pins[name.strip()] = version.strip()
    return pins


def version_tuple(version: str) -> tuple[int, ...]:
    """A release version as a comparable tuple (releases are X.Y.Z)."""
    if re.fullmatch(r"[0-9]+\.[0-9]+(?:\.[0-9]+)?", version) is None:
        raise ValueError("expected a stable X.Y or X.Y.Z release")
    return tuple(int(part) for part in version.split("."))


def classify(pinned: str, released: str) -> str:
    """How far a pin trails a release: ``current``, ``patch`` or ``minor``."""
    mine, theirs = version_tuple(pinned), version_tuple(released)
    width = max(len(mine), len(theirs))
    mine += (0,) * (width - len(mine))
    theirs += (0,) * (width - len(theirs))
    if mine >= theirs:
        return "current"
    if mine[:2] == theirs[:2]:
        return "patch"
    return "minor"


def review(
    pinned: dict[str, str], index: dict[str, tuple[str, frozenset[str]]]
) -> tuple[list[tuple[str, str, str]], list[tuple[str, str, str]]]:
    """(errors, warnings) for a pin set against a fetched release index.

    An error is a pin that no longer resolves on the index or trails a
    release by a minor version or more; a warning is patch-level lag.
    """
    errors: list[tuple[str, str, str]] = []
    warnings: list[tuple[str, str, str]] = []
    for package, pinned_version in sorted(pinned.items()):
        if package not in index:
            errors.append((package, pinned_version, "is missing from the index"))
            continue
        latest, released = index[package]
        if pinned_version not in released:
            errors.append(
                (
                    package,
                    pinned_version,
                    f"is not a released version (latest {latest})",
                )
            )
            continue
        verdict = classify(pinned_version, latest)
        if verdict == "minor":
            errors.append(
                (
                    package,
                    pinned_version,
                    f"trails release {latest} by a minor version or more",
                )
            )
        elif verdict == "patch":
            warnings.append(
                (package, pinned_version, f"trails release {latest} by patch versions")
            )
    return errors, warnings


def fetch_releases(package: str) -> tuple[str, frozenset[str]]:
    """(latest version, released versions) from the PyPI JSON API."""
    try:
        with urllib.request.urlopen(  # nosec B310 - the URL is the pinned PyPI JSON API over https
            PYPI_URL.format(package=package), timeout=30
        ) as body:
            document = json.load(body)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise IndexMiss(package) from error
        raise
    releases = document["releases"]
    if not isinstance(releases, dict):
        raise ValueError("invalid release index")
    available = set()
    for version, files in releases.items():
        if not isinstance(files, list) or any(
            not isinstance(file, dict) or type(file.get("yanked")) is not bool
            for file in files
        ):
            raise ValueError("invalid release file metadata")
        if any(not file["yanked"] for file in files):
            available.add(version)
    stable = [v for v in available if re.fullmatch(r"[0-9]+\.[0-9]+(?:\.[0-9]+)?", v)]
    if not stable:
        raise ValueError("no available stable releases")
    return max(stable, key=version_tuple), frozenset(available)


def main(argv: list[str] | None = None, *, fetch=fetch_releases) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pyproject", type=Path, default=Path("pyproject.toml"))
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="print every pin, not just the ones that matter",
    )
    args = parser.parse_args(argv)

    try:
        pinned = pinned_versions(args.pyproject.read_bytes())
    except (OSError, ValueError, KeyError) as error:
        print(f"pin drift check could not read the pins: {error}", file=sys.stderr)
        return 2
    if not pinned:
        print("pin drift check found no exact pins to track", file=sys.stderr)
        return 2

    index: dict[str, tuple[str, frozenset[str]]] = {}
    for package in sorted(pinned):
        try:
            index[package] = fetch(package)
        except IndexMiss:
            continue
        except Exception as error:
            print(
                f"pin drift check could not query PyPI for {package}: {error}",
                file=sys.stderr,
            )
            return 2

    try:
        errors, warnings = review(pinned, index)
    except ValueError as error:
        print(f"pin drift check cannot compare versions: {error}", file=sys.stderr)
        return 2
    if args.verbose:
        for package in sorted(pinned):
            if package not in index:
                print(f"{package}: pinned {pinned[package]}, absent from the index")
                continue
            latest, released = index[package]
            print(f"{package}: pinned {pinned[package]}, released {latest}")
    for package, pinned_version, reason in warnings:
        print(f"Patch lag: {package} pin {pinned_version} {reason}")
    for package, pinned_version, reason in errors:
        print(f"::error::{package} pin {pinned_version} {reason}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
