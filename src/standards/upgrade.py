"""`standards-upgrade`: commit this release's shared copies into the PR that
moves a repository's agent-standards pin (ci.md, "Upgrades").

The reusable workflow `.github/workflows/standards-upgrade.yml` runs it on
the PR's branch, then pushes what it committed. It reads the commit the
action and `setup-just` pin, refuses one that is not a release tag of
agent-standards, runs `standards-sync` from exactly that commit, and commits
the files the sync changed. A repeat run finds nothing to commit.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from standards.gitio import commit_paths, remote_tag_commits, uncommitted_paths
from standards.pins import PinProblem, pinned_commit
from standards.shared import ACTION_REPOSITORY
from standards.sync import EXIT_EDITED_OBSOLETE, EXIT_OK

EXIT_DIRTY_TREE = 6
EXIT_NO_SINGLE_PIN = 7
EXIT_UNRELEASED = 8
EXIT_SYNC_FAILED = 9
SOURCE_URL = f"https://github.com/{ACTION_REPOSITORY}"
RELEASE_TAG_PREFIX = "v"
COMMIT_MESSAGE = "Sync the shared copies with agent-standards {tag}"
ACTIONS_ENV = "GITHUB_ACTIONS"
ACTIONS_TRUE = "true"

SyncRunner = Callable[[Path, str], int]


def run_sync(repo: Path, commit: str) -> int:
    """Run `standards-sync` from exactly the pinned commit, not from the
    version running this command."""
    command = [
        "uvx",
        "--from",
        f"git+{SOURCE_URL}@{commit}",
        "standards-sync",
        "--repo",
        str(repo),
    ]
    return subprocess.run(command, check=False).returncode


def release_tag(commit: str, url: str = SOURCE_URL) -> str | None:
    """The release tag (`v…`) that points to the commit, if any."""
    tags = remote_tag_commits(url)
    released = [
        name
        for name, sha in tags.items()
        if sha == commit and name.startswith(RELEASE_TAG_PREFIX)
    ]
    return min(released) if released else None


def _error(message: str) -> None:
    if os.environ.get(ACTIONS_ENV) == ACTIONS_TRUE:
        print(f"::error title=standards-upgrade::{message}", file=sys.stderr)
    else:
        print(message, file=sys.stderr)


def upgrade(repo: Path, sync: SyncRunner = run_sync, url: str = SOURCE_URL) -> int:
    """Commit the pinned release's copies into the checked-out branch; returns
    the exit code. Writes nothing when it refuses."""
    if uncommitted_paths(repo):
        _error("The checkout has uncommitted changes; nothing was synced.")
        return EXIT_DIRTY_TREE
    commit = pinned_commit(repo)
    if isinstance(commit, PinProblem):
        _error(
            f"{commit} Make the action and setup-just pin the same release "
            "commit by its full SHA."
        )
        return EXIT_NO_SINGLE_PIN
    tag = release_tag(commit, url)
    if tag is None:
        _error(
            f"{commit} is not the commit of an agent-standards release tag; "
            "pin a released commit."
        )
        return EXIT_UNRELEASED
    code = sync(repo, commit)
    if code not in (EXIT_OK, EXIT_EDITED_OBSOLETE):
        _error(f"standards-sync {tag} exited with {code}; nothing was committed.")
        return EXIT_SYNC_FAILED
    changed = uncommitted_paths(repo)
    if changed:
        commit_paths(repo, changed, COMMIT_MESSAGE.format(tag=tag))
        print(f"Committed the {tag} copies: {', '.join(changed)}")
    else:
        print(f"The shared copies already match {tag}.")
    if code == EXIT_EDITED_OBSOLETE:
        _error(
            "An obsolete copy was edited here and kept; see the sync output "
            "above. Delete it, or remove its line from the inventory."
        )
    return code


def main(argv: list[str] | None = None) -> int:
    """Command line entry point; returns the exit code."""
    parser = argparse.ArgumentParser(
        prog="standards-upgrade",
        description="Commit the pinned agent-standards release's shared copies.",
    )
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    args = parser.parse_args(argv)
    return upgrade(args.repo.resolve())
