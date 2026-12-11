"""Which agent-standards commit a repository's workflows pin."""

from __future__ import annotations

import pytest

from conftest import Repo
from standards.check_shared import check_shared_copies
from standards.pins import PinProblem, pinned_commit, read_pins
from standards.project_config import load_project

OLD = "a" * 40
NEW = "b" * 40
ACTION = "FacundoTripelhorn/agent-standards"
SETUP_JUST = f"{ACTION}/setup-just"
UPGRADE = f"{ACTION}/.github/workflows/standards-upgrade.yml"


def workflow(*uses: str) -> str:
    steps = "".join(f"      - uses: {line}\n" for line in uses)
    return "jobs:\n  a:\n    steps:\n" + steps


def test_the_action_and_setup_just_agreeing(repo: Repo) -> None:
    repo.write(
        ".github/workflows/ci.yml",
        workflow(f"{ACTION}@{NEW}  # v0.12.0", f"'{SETUP_JUST}@{NEW}'"),
    )
    assert pinned_commit(repo.root) == NEW
    assert [(p.reference, p.line) for p in read_pins(repo.root)] == [
        (ACTION, 4),
        (SETUP_JUST, 5),
    ]


def test_setup_just_on_another_commit_is_a_conflict(repo: Repo) -> None:
    repo.write(".github/workflows/ci.yml", workflow(f"{ACTION}@{NEW}"))
    repo.write(".github/workflows/tools.yml", workflow(f"{SETUP_JUST}@{OLD}"))
    assert pinned_commit(repo.root) is PinProblem.CONFLICT


@pytest.mark.parametrize("ref", ["v0.12.0", "main", NEW[:12], NEW.upper()])
def test_a_ref_that_is_not_a_full_sha(repo: Repo, ref: str) -> None:
    repo.write(
        ".github/workflows/ci.yml",
        workflow(f"{ACTION}@{NEW}", f"{SETUP_JUST}@{ref}"),
    )
    assert pinned_commit(repo.root) is PinProblem.NOT_SHA


def test_the_upgrade_workflow_and_comments_are_not_pins(repo: Repo) -> None:
    repo.write(
        ".github/workflows/ci.yml",
        f"# - uses: {SETUP_JUST}@{OLD}\n" + workflow(f"{ACTION}@{NEW}"),
    )
    repo.write(".github/workflows/upgrade.yml", workflow(f"{UPGRADE}@{OLD}"))
    assert pinned_commit(repo.root) == NEW
    assert [p.reference for p in read_pins(repo.root)] == [ACTION]


def test_no_pin_at_all(repo: Repo) -> None:
    repo.write(".github/workflows/ci.yml", workflow("actions/checkout@" + OLD))
    assert pinned_commit(repo.root) is PinProblem.MISSING


def test_the_drift_fix_says_why_there_is_no_single_pin(repo: Repo) -> None:
    repo.write(
        ".github/workflows/ci.yml",
        workflow(f"{ACTION}@{NEW}", f"{SETUP_JUST}@{OLD}"),
    )
    (repo.root / "docs/agent/rules/code.md").write_text("edited\n")
    project, _ = load_project(repo.root)
    [finding] = check_shared_copies(repo.root, project)
    assert finding.fix.startswith(PinProblem.CONFLICT)
    assert "exactly one full-SHA" in finding.fix
