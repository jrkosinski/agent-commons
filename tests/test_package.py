"""The package as installed."""

from __future__ import annotations

import re
import subprocess
import sys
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


def test_backends_stays_the_function_once_a_backend_is_imported() -> None:
    script = (
        "import agent_commons, agent_commons.plugins.scripted; "
        "import agent_commons.plugins.claude_code as claude_code; "
        "assert callable(agent_commons.backends), agent_commons.backends; "
        "agent_commons.backends()"
    )
    done = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, done.stderr
