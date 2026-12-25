"""GitHub's rules for the repo, kept in `.github/rulesets/`, agree with the workflows they guard.

GitHub names a required check by its job's name, with the matrix values filled in. A job renamed,
or a Python version taken out of the matrix, without the same change to the ruleset, leaves a
required check that nothing reports, and every pull request waits on it. A job or a version added
without it isn't required at all. These tests hold the two in step. Applying a ruleset to GitHub
is a separate step, in `docs/decisions/0013-main-and-the-release-tags.md`.
"""

from __future__ import annotations

import itertools
import json
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
RULESETS = ROOT / ".github" / "rulesets"

# The GitHub Actions app: a required check pinned to it can't be passed by another app that posts
# a status with the same name.
GITHUB_ACTIONS = 15368
# The repository role GitHub numbers 5: admin.
ADMIN_ROLE = 5

MATRIX_VALUE = re.compile(r"\$\{\{\s*matrix\.([\w-]+)\s*\}\}")


def workflow(name: str) -> dict[str, Any]:
    loaded = yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def triggers(loaded: dict[Any, Any]) -> dict[str, Any]:
    # YAML 1.1 reads a bare `on` as true.
    found = loaded.get("on", loaded.get(True))
    assert isinstance(found, dict)
    return found


def ruleset(name: str) -> dict[str, Any]:
    loaded = json.loads((RULESETS / name).read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def rules(loaded: dict[str, Any]) -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {rule["type"]: rule for rule in loaded["rules"]}
    return found


def filled_in(template: str, values: dict[str, Any]) -> str:
    # A name that uses no matrix value gets them all, in parentheses, in the matrix's order.
    if values and not MATRIX_VALUE.search(template):
        return f"{template} ({', '.join(str(value) for value in values.values())})"
    return MATRIX_VALUE.sub(lambda found: str(values[found[1]]), template)


def check_names(loaded: dict[str, Any]) -> set[str]:
    """Every check a workflow's jobs report, named as GitHub names them."""
    names = set()
    for job_id, job in loaded["jobs"].items():
        if "uses" in job:
            # GitHub names those `<this job> / <the called job>`.
            raise ValueError(f"{job_id}: this test can't name a reusable workflow's jobs")
        template = job.get("name", job_id)
        matrix = job.get("strategy", {}).get("matrix", {})
        if {"include", "exclude"} & set(matrix):
            raise ValueError(f"{job_id}: this test can't expand a matrix with include or exclude")
        keys = list(matrix)
        for values in itertools.product(*(matrix[key] for key in keys)):
            names.add(filled_in(template, dict(zip(keys, values, strict=True))))
    return names


def test_every_ci_job_is_a_required_check_on_main() -> None:
    required = rules(ruleset("main.json"))["required_status_checks"]["parameters"]
    contexts = {check["context"] for check in required["required_status_checks"]}
    assert contexts == check_names(workflow("ci.yml"))


def test_check_names_add_the_matrix_values_to_a_name_without_them() -> None:
    loaded = {
        "jobs": {
            "build": {"strategy": {"matrix": {"python": ["3.12"], "os": ["linux", "macos"]}}},
            "tests": {"name": "Tests", "strategy": {"matrix": {"python": ["3.13"]}}},
        }
    }
    assert check_names(loaded) == {
        "build (3.12, linux)",
        "build (3.12, macos)",
        "Tests (3.13)",
    }


def test_check_names_refuse_a_reusable_workflow_job() -> None:
    loaded = {"jobs": {"ci": {"name": "CI", "uses": "./.github/workflows/ci.yml"}}}
    with pytest.raises(ValueError, match="reusable workflow"):
        check_names(loaded)


def test_check_names_refuse_a_matrix_they_cant_expand() -> None:
    loaded = {"jobs": {"tests": {"strategy": {"matrix": {"python": ["3.12"], "include": []}}}}}
    with pytest.raises(ValueError, match="include or exclude"):
        check_names(loaded)


def test_check_names_fill_in_the_matrix() -> None:
    loaded = {
        "jobs": {
            "tests": {
                "name": "Tests (Python ${{ matrix.python }}, ${{matrix.os}})",
                "strategy": {"matrix": {"python": ["3.12", "3.13"], "os": ["linux"]}},
            },
            "lint": {},
        }
    }
    assert check_names(loaded) == {
        "Tests (Python 3.12, linux)",
        "Tests (Python 3.13, linux)",
        "lint",
    }


def test_the_required_checks_come_from_github_actions() -> None:
    required = rules(ruleset("main.json"))["required_status_checks"]["parameters"]
    assert {check.get("integration_id") for check in required["required_status_checks"]} == {
        GITHUB_ACTIONS
    }


def test_the_checks_run_on_the_branch_as_it_would_merge() -> None:
    required = rules(ruleset("main.json"))["required_status_checks"]["parameters"]
    assert required["strict_required_status_checks_policy"] is True


def test_ci_reports_on_every_pull_request() -> None:
    # A filter on the trigger would leave a required check unreported on some pull requests, and
    # those could never merge.
    on_pull_request = triggers(workflow("ci.yml"))["pull_request"]
    assert not on_pull_request


def test_main_changes_only_through_a_pull_request() -> None:
    main = ruleset("main.json")
    assert main["target"] == "branch"
    assert main["enforcement"] == "active"
    assert main["conditions"]["ref_name"]["include"] == ["refs/heads/main"]
    assert {"pull_request", "required_status_checks", "non_fast_forward", "deletion"} <= set(
        rules(main)
    )


def test_nobody_bypasses_the_rules_on_main() -> None:
    assert ruleset("main.json")["bypass_actors"] == []


def test_a_pull_request_needs_no_approval() -> None:
    # The owner is the only maintainer, and GitHub doesn't let an author approve their own pull
    # request. The review is the one logged on it.
    review = rules(ruleset("main.json"))["pull_request"]["parameters"]
    assert review["required_approving_review_count"] == 0
    assert review["required_reviewers"] == []
    assert review["require_extra_approval_for_unattributed_changes"] is False


def test_the_tag_rules_cover_every_tag_that_releases() -> None:
    tags = ruleset("release-tags.json")
    patterns = triggers(workflow("release.yml"))["push"]["tags"]
    released = {f"refs/tags/{pattern}" for pattern in patterns}
    assert tags["target"] == "tag"
    assert tags["enforcement"] == "active"
    assert released <= set(tags["conditions"]["ref_name"]["include"])


def test_only_an_admin_creates_moves_or_deletes_a_release_tag() -> None:
    tags = ruleset("release-tags.json")
    assert {"creation", "update", "deletion", "non_fast_forward"} <= set(rules(tags))
    assert tags["bypass_actors"] == [
        {"actor_id": ADMIN_ROLE, "actor_type": "RepositoryRole", "bypass_mode": "always"}
    ]


def test_the_rulesets_are_valid_json_with_a_name() -> None:
    files = sorted(RULESETS.glob("*.json"))
    assert [path.name for path in files] == ["main.json", "release-tags.json"]
    for path in files:
        assert ruleset(path.name)["name"]
