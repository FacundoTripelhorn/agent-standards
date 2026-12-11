"""Epics: the epic issue template is a shared copy, and the size ratchet of
an issue PR compares against the epic branch it targets."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from conftest import Repo
from standards.check_shared import check_shared_copies
from standards.constants import Check
from standards.project_config import load_project
from standards.run import collect
from standards.shared import EPIC_TEMPLATE, shared_root, shared_text
from standards.sync import main as sync

ROOT = Path(__file__).parents[1]
EPIC_SECTIONS = [
    "**Goal:**",
    "**Sub-issues in order:**",
    "**Owner gates:**",
    "**Done when:**",
]
ISSUE_PR = "GHOST-31 Add the export button"


def long_function(lines: int) -> str:
    body = "\n".join(f"  const v{i} = {i};" for i in range(lines - 2))
    return f"export function big() {{\n{body}\n}}\n"


def drift(repo: Repo) -> list[str]:
    project, _ = load_project(repo.root)
    return sorted(f.path or "" for f in check_shared_copies(repo.root, project))


def test_the_epic_template_has_its_sections_in_order() -> None:
    text = (ROOT / EPIC_TEMPLATE).read_text()
    positions = [text.index(section) for section in EPIC_SECTIONS]
    assert positions == sorted(positions)


def test_the_epic_template_is_synced_and_checked(repo: Repo) -> None:
    path = repo.root / EPIC_TEMPLATE
    assert path.read_text() == shared_text(shared_root(), EPIC_TEMPLATE)
    path.write_text("edited\n")
    assert drift(repo) == [EPIC_TEMPLATE]
    assert sync(["--repo", str(repo.root)]) == 0
    assert drift(repo) == []


def test_a_linear_repository_gets_no_epic_template(repo: Repo) -> None:
    project = (repo.root / "project.yml").read_text()
    repo.write("project.yml", project.replace("tracker: github", "tracker: linear"))
    (repo.root / EPIC_TEMPLATE).unlink()
    assert sync(["--repo", str(repo.root)]) == 0
    assert not (repo.root / EPIC_TEMPLATE).exists()
    assert drift(repo) == []


def test_an_issue_pr_into_an_epic_branch_is_compared_with_that_branch(
    repo: Repo, event: Callable[..., None]
) -> None:
    default_branch = repo.commit()
    # An earlier issue of the epic, already merged into the epic branch.
    repo.write("src/old.ts", long_function(60))
    epic_branch = repo.commit()
    repo.write("src/a.ts", "export const ok = 1;\n")
    repo.commit()

    event({"pull_request": {"title": ISSUE_PR, "base": {"sha": epic_branch}}})
    findings, _ = collect(repo.root, None)
    assert [f for f in findings if f.check is Check.FUNCTION_SIZE] == []

    # Against the default branch the epic's earlier work would count as new.
    event({"pull_request": {"title": ISSUE_PR, "base": {"sha": default_branch}}})
    findings, _ = collect(repo.root, None)
    assert [f.path for f in findings if f.check is Check.FUNCTION_SIZE] == [
        "src/old.ts"
    ]


def test_growth_on_an_epic_branch_is_still_reported(
    repo: Repo, event: Callable[..., None]
) -> None:
    repo.write("src/old.ts", long_function(60))
    epic_branch = repo.commit()
    repo.write("src/old.ts", long_function(61))
    repo.commit()
    event({"pull_request": {"title": ISSUE_PR, "base": {"sha": epic_branch}}})
    findings, _ = collect(repo.root, None)
    [finding] = [f for f in findings if f.check is Check.FUNCTION_SIZE]
    assert "grew from 60" in finding.message
