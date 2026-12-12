"""The release script: the tag must match the version, and the changelog must have notes for it."""

import tomllib
from pathlib import Path

import pytest

from release import ReleaseError, check_tag, is_prerelease, main, notes_for

ROOT = Path(__file__).resolve().parents[1]

CHANGELOG = """\
# Changelog

Every release, newest first.

## [Unreleased]

## [0.2.0] - 2027-01-10

### Added

- The learner

## [0.1.0] - 2026-12-20

The first working version.

## [0.0.1] - 2026-12-05

## [0.0.0] - 2026-12-01

Never released.

[Unreleased]: https://example.com/compare/v0.2.0...HEAD
[0.2.0]: https://example.com/releases/tag/v0.2.0
"""


def test_a_tag_matching_the_version_passes() -> None:
    assert check_tag("v0.1.0", "0.1.0") == "0.1.0"


@pytest.mark.parametrize(
    ("tag", "declared"),
    [
        ("0.1.0", "0.1.0"),
        ("v", "0.1.0"),
        ("v0.1.1", "0.1.0"),
        ("release-0.1.0", "0.1.0"),
        ("v0.1.0-final", "0.1.0"),
    ],
)
def test_a_tag_not_matching_the_version_is_refused(tag: str, declared: str) -> None:
    with pytest.raises(ReleaseError):
        check_tag(tag, declared)


def test_notes_are_the_versions_section_alone() -> None:
    assert notes_for("0.2.0", CHANGELOG) == "### Added\n\n- The learner"


def test_notes_for_the_last_section_stop_before_the_link_references() -> None:
    assert notes_for("0.0.0", CHANGELOG) == "Never released."


@pytest.mark.parametrize("version", ["0.3.0", "0.1", "0x1x0"])
def test_a_version_with_no_section_is_refused(version: str) -> None:
    with pytest.raises(ReleaseError, match="no section"):
        notes_for(version, CHANGELOG)


def test_an_empty_section_is_refused() -> None:
    with pytest.raises(ReleaseError, match="empty"):
        notes_for("0.0.1", CHANGELOG)


LINKED = """\
# Changelog

## [0.2.0] - 2027-01-10

- Fixed the crash ([#12])
- A line that only looks like a definition:

[note]: kept, since it's inside the section

- More after it

## [0.1.0] - 2026-12-20

- Earlier ([#9])

[#12]: https://example.com/pull/12
[#9]: https://example.com/pull/9
[0.2.0]: https://example.com/releases/tag/v0.2.0
"""


def test_notes_keep_the_link_definitions_they_use() -> None:
    notes = notes_for("0.2.0", LINKED)
    assert notes.endswith("- More after it\n\n[#12]: https://example.com/pull/12")
    assert "[#9]" not in notes
    assert "[0.2.0]: " not in notes


def test_a_definition_inside_a_section_doesnt_end_it() -> None:
    assert "- More after it" in notes_for("0.2.0", LINKED)


@pytest.mark.parametrize(
    "version", ["0.1.0a1", "0.1.0b2", "0.1.0rc1", "0.1.0.dev3", "1.0.0-rc.1", "1.0RC1", "2.0c1"]
)
def test_pre_releases_are_recognised(version: str) -> None:
    assert is_prerelease(version)


@pytest.mark.parametrize("version", ["0.1.0", "1.0.post1", "1.0+abc1", "10.0.0", "2.0.0+build.c1"])
def test_final_releases_are_recognised(version: str) -> None:
    assert not is_prerelease(version)


def write_project(root: Path, version: str) -> None:
    (root / "pyproject.toml").write_text(f'[project]\nversion = "{version}"\n', encoding="utf-8")
    (root / "CHANGELOG.md").write_text(CHANGELOG, encoding="utf-8")


def test_main_prints_the_notes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write_project(tmp_path, "0.1.0")
    assert main(["release.py", "v0.1.0"], root=tmp_path) == 0
    assert capsys.readouterr().out == "The first working version.\n"


def test_main_refuses_a_mismatched_tag(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write_project(tmp_path, "0.1.0")
    assert main(["release.py", "v0.2.0"], root=tmp_path) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "release refused" in captured.err


def test_main_needs_exactly_one_tag(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["release.py"], root=tmp_path) == 2
    assert "usage" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("pyproject", "changelog"),
    [
        ('[project]\nversion = "0.1.0"\n', None),
        ('[project]\nname = "x"\ndynamic = ["version"]\n', CHANGELOG),
        ("[project\nversion = 0.1.0\n", CHANGELOG),
        (None, CHANGELOG),
    ],
    ids=["no changelog", "no literal version", "malformed toml", "no pyproject"],
)
def test_main_refuses_a_broken_project_with_a_reason(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    pyproject: str | None,
    changelog: str | None,
) -> None:
    if pyproject is not None:
        (tmp_path / "pyproject.toml").write_text(pyproject, encoding="utf-8")
    if changelog is not None:
        (tmp_path / "CHANGELOG.md").write_text(changelog, encoding="utf-8")
    assert main(["release.py", "v0.1.0"], root=tmp_path) == 1
    assert "release refused" in capsys.readouterr().err


@pytest.mark.parametrize(("version", "flag"), [("0.1.0", "false"), ("0.1.0rc1", "true")])
def test_main_writes_whether_its_a_pre_release(tmp_path: Path, version: str, flag: str) -> None:
    (tmp_path / "pyproject.toml").write_text(
        f'[project]\nversion = "{version}"\n', encoding="utf-8"
    )
    (tmp_path / "CHANGELOG.md").write_text(f"## [{version}]\n\nNotes.\n", encoding="utf-8")
    output = tmp_path / "github-output"
    output.write_text("earlier=kept\n", encoding="utf-8")
    assert main(["release.py", f"v{version}"], root=tmp_path, output=output) == 0
    assert output.read_text(encoding="utf-8") == f"earlier=kept\nprerelease={flag}\n"


def test_the_changelog_has_notes_for_the_current_version() -> None:
    with (ROOT / "pyproject.toml").open("rb") as file:
        version = tomllib.load(file)["project"]["version"]
    assert notes_for(version, (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
