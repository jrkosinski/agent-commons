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


def test_the_pod_extra_declares_what_the_backend_imports() -> None:
    project = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))["project"]
    names = {re.split(r"[<>=\[ ]", d)[0] for d in project["optional-dependencies"]["pod"]}
    assert {"mcp", "httpx2"} <= names


def test_the_readme_and_the_docstring_name_every_backend_shipped() -> None:
    import tomllib

    import agent_commons

    root = Path(__file__).resolve().parents[1]
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    shipped = project["project"]["entry-points"]["agent_commons.backends"]
    introduction = (root / "README.md").read_text(encoding="utf-8").split("## ")[0]
    for name in shipped:
        assert f"`{name}`" in introduction, name
        assert f"`{name}`" in (agent_commons.__doc__ or ""), name
