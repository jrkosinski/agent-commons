"""The package as installed."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import agent_commons

ROOT = Path(__file__).resolve().parents[1]


def test_version_is_the_declared_one() -> None:
    with (ROOT / "pyproject.toml").open("rb") as file:
        declared = tomllib.load(file)["project"]["version"]
    assert agent_commons.__version__ == declared


def test_the_package_ships_its_types() -> None:
    assert (Path(agent_commons.__file__).parent / "py.typed").exists()


def test_changelog_has_an_unreleased_section() -> None:
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert re.search(r"^## \[Unreleased\]", changelog, flags=re.MULTILINE)
