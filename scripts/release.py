"""Check a release tag against the project, and print the release notes for it.

The release workflow runs it before building anything:

    python scripts/release.py vX.Y.Z > release-notes.md

It refuses a tag that isn't `v` followed by the version in `pyproject.toml`, and a version whose
section in `CHANGELOG.md` is missing or empty. The notes it prints are that section's body, with
the link definitions the section uses. When `GITHUB_OUTPUT` is set, it also records there whether
the version is a pre-release.
"""

from __future__ import annotations

import os
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

LINK_DEFINITION = re.compile(r"^\[([^\]\n]+)\]:\s+\S")

# PEP 440's pre-release and development segments, in normalized and unnormalized spellings.
PRE_RELEASE = re.compile(r"\d[._-]?(?:a|b|c|rc|alpha|beta|pre|preview|dev)[._-]?\d*", re.IGNORECASE)


class ReleaseError(Exception):
    """A release that mustn't go ahead, and why."""


def check_tag(tag: str, declared: str) -> str:
    """Return the version a tag names, if it's `v` followed by the declared version."""
    if tag != f"v{declared}":
        raise ReleaseError(f"tag {tag!r} doesn't match the version in pyproject.toml, {declared!r}")
    return declared


def is_prerelease(version: str) -> bool:
    """Say whether a version is a pre-release or a development release, by PEP 440's rules."""
    public = version.split("+", 1)[0]
    return PRE_RELEASE.search(public) is not None


def split_link_definitions(changelog: str) -> tuple[str, list[str]]:
    """Split off the block of link definitions that closes a Keep a Changelog file."""
    lines = changelog.rstrip("\n").split("\n")
    end = len(lines)
    while end > 0 and (LINK_DEFINITION.match(lines[end - 1]) or not lines[end - 1].strip()):
        end -= 1
    return "\n".join(lines[:end]), [line for line in lines[end:] if line.strip()]


def notes_for(version: str, changelog: str) -> str:
    """Return the body of the changelog section headed `## [<version>]`.

    The section ends at the next `## ` heading or at the link definitions that close the file. The
    definitions the section refers to are added at the end, keeping its reference links working.
    """
    body, definitions = split_link_definitions(changelog)
    section = re.search(
        rf"^## \[{re.escape(version)}\][^\n]*$(.*?)(?=^## |\Z)",
        body,
        flags=re.MULTILINE | re.DOTALL,
    )
    if section is None:
        raise ReleaseError(f"CHANGELOG.md has no section for {version}")
    notes = section.group(1).strip()
    if not notes:
        raise ReleaseError(f"CHANGELOG.md's section for {version} is empty")
    used = [
        definition
        for definition in definitions
        if (label := LINK_DEFINITION.match(definition)) and f"[{label.group(1)}]" in notes
    ]
    return "\n\n".join([notes, "\n".join(used)]) if used else notes


def declared_version(root: Path) -> str:
    """Return the literal version in `pyproject.toml`."""
    try:
        with (root / "pyproject.toml").open("rb") as file:
            version = tomllib.load(file)["project"]["version"]
    except OSError as error:
        raise ReleaseError(f"can't read pyproject.toml: {error}") from error
    except tomllib.TOMLDecodeError as error:
        raise ReleaseError(f"pyproject.toml isn't valid TOML: {error}") from error
    except KeyError as error:
        raise ReleaseError("pyproject.toml has no literal [project] version") from error
    if not isinstance(version, str):
        raise ReleaseError("pyproject.toml's [project] version isn't a string")
    return version


def main(argv: list[str], *, root: Path = ROOT, output: Path | None = None) -> int:
    """Check the tag in `argv` and print its notes. Returns the exit code.

    `output`, when given, is the file GitHub Actions reads step outputs from.
    """
    if len(argv) != 2:
        sys.stderr.write("usage: release.py vX.Y.Z\n")
        return 2
    try:
        version = check_tag(argv[1], declared_version(root))
        try:
            changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8")
        except OSError as error:
            raise ReleaseError(f"can't read CHANGELOG.md: {error}") from error
        notes = notes_for(version, changelog)
    except ReleaseError as error:
        sys.stderr.write(f"release refused: {error}\n")
        return 1
    if output is not None:
        with output.open("a", encoding="utf-8") as file:
            file.write(f"prerelease={str(is_prerelease(version)).lower()}\n")
    sys.stdout.write(f"{notes}\n")
    return 0


if __name__ == "__main__":
    github_output = os.environ.get("GITHUB_OUTPUT")
    raise SystemExit(main(sys.argv, output=Path(github_output) if github_output else None))
