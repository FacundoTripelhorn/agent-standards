"""`standards-upgrade` on a Dependabot-style branch that moved the pin."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from conftest import Repo
from standards.manifest import MANIFEST_FILE
from standards.sync import EXIT_EDITED_OBSOLETE
from standards.sync import main as sync_main
from standards.upgrade import (
    EXIT_DIRTY_TREE,
    EXIT_NO_SINGLE_PIN,
    EXIT_SYNC_FAILED,
    EXIT_UNRELEASED,
    SyncRunner,
    release_tag,
    upgrade,
)

ACTION = "FacundoTripelhorn/agent-standards"
CODE_RULE = "docs/agent/rules/code.md"


def git(path: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(path), *args], capture_output=True, text=True, check=True
    ).stdout.strip()


@pytest.fixture
def source(tmp_path: Path) -> Repo:
    """Stands in for agent-standards: commits and their tags."""
    created = Repo(tmp_path / "source")
    created.write("README.md", "releases\n")
    created.commit("release")
    return created


def tag(source: Repo, name: str, annotated: bool = False) -> str:
    head = git(source.root, "rev-parse", "HEAD")
    extra = ["-a", "-m", name] if annotated else []
    git(source.root, "tag", *extra, name)
    return head


def pin(repo: Repo, commit: str, setup_just: str | None = None) -> None:
    steps = f"      - uses: {ACTION}@{commit}  # v0.11.0\n"
    steps += f"      - uses: {ACTION}/setup-just@{setup_just or commit}\n"
    repo.write(".github/workflows/ci.yml", "jobs:\n  a:\n    steps:\n" + steps)
    repo.commit("Bump agent-standards")


def in_process(repo: Path, commit: str) -> int:
    return sync_main(["--repo", str(repo)])


def run(repo: Repo, source: Repo, sync: SyncRunner = in_process) -> int:
    return upgrade(repo.root, sync, str(source.root))


def test_the_new_copies_land_in_one_commit(repo: Repo, source: Repo) -> None:
    repo.write(CODE_RULE, "the old release's rule\n")
    (repo.root / MANIFEST_FILE).unlink()
    pin(repo, tag(source, "v0.11.0"))
    head = git(repo.root, "rev-parse", "HEAD")
    assert run(repo, source) == 0
    assert git(repo.root, "log", "-1", "--format=%s") == (
        "Sync the shared copies with agent-standards v0.11.0"
    )
    files = git(repo.root, "diff", "--name-only", head, "HEAD").splitlines()
    assert sorted(files) == sorted([CODE_RULE, MANIFEST_FILE])
    assert git(repo.root, "status", "--porcelain") == ""
    # A second run (Dependabot rebased, the workflow ran again) adds nothing.
    assert run(repo, source) == 0
    assert git(repo.root, "rev-list", "--count", f"{head}..HEAD") == "1"


def test_an_annotated_release_tag_counts(repo: Repo, source: Repo) -> None:
    commit = tag(source, "v0.11.0", annotated=True)
    assert release_tag(commit, str(source.root)) == "v0.11.0"
    pin(repo, commit)
    assert run(repo, source) == 0


@pytest.mark.parametrize("name", [None, "nightly"])
def test_a_commit_without_a_release_tag_is_refused(
    repo: Repo, source: Repo, name: str | None
) -> None:
    commit = git(source.root, "rev-parse", "HEAD")
    if name:
        tag(source, name)
    pin(repo, commit)
    repo.write(CODE_RULE, "old\n")
    repo.commit()
    head = git(repo.root, "rev-parse", "HEAD")
    assert run(repo, source) == EXIT_UNRELEASED
    assert git(repo.root, "rev-parse", "HEAD") == head
    assert (repo.root / CODE_RULE).read_text() == "old\n"


def test_conflicting_pins_are_refused(repo: Repo, source: Repo) -> None:
    pin(repo, tag(source, "v0.11.0"), setup_just="c" * 40)
    head = git(repo.root, "rev-parse", "HEAD")
    assert run(repo, source) == EXIT_NO_SINGLE_PIN
    assert git(repo.root, "rev-parse", "HEAD") == head


def test_a_dirty_checkout_is_refused(repo: Repo, source: Repo) -> None:
    pin(repo, tag(source, "v0.11.0"))
    repo.write("notes.txt", "not committed\n")
    assert run(repo, source) == EXIT_DIRTY_TREE


def test_a_failed_sync_commits_nothing(repo: Repo, source: Repo) -> None:
    pin(repo, tag(source, "v0.11.0"))
    head = git(repo.root, "rev-parse", "HEAD")
    assert run(repo, source, lambda root, commit: 2) == EXIT_SYNC_FAILED
    assert git(repo.root, "rev-parse", "HEAD") == head


def test_an_edited_obsolete_copy_commits_the_rest_and_fails(
    repo: Repo, source: Repo
) -> None:
    pin(repo, tag(source, "v0.11.0"))
    head = git(repo.root, "rev-parse", "HEAD")

    def sync_keeping_one(root: Path, commit: str) -> int:
        (root / CODE_RULE).write_text("new rule\n")
        return EXIT_EDITED_OBSOLETE

    assert run(repo, source, sync_keeping_one) == EXIT_EDITED_OBSOLETE
    assert git(repo.root, "diff", "--name-only", head, "HEAD") == CODE_RULE
