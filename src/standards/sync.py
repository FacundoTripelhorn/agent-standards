"""`standards-sync`: write this version's shared files into a repository.

    uvx --from git+https://github.com/FacundoTripelhorn/agent-standards@<sha> \\
        standards-sync

Writes `docs/agent/rules/*.md`, the PR template and (unless project.yml says
`tracker: linear`) the work-item and epic issue templates, and replaces the
shared block in `AGENTS.md`. It records the copies it manages in
`.github/agent-standards.sha256` and deletes a recorded copy that this
version no longer ships, unless it was edited (see `manifest`). With
`--check` it only reports what would change.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from pathlib import Path

from standards.manifest import (
    MANIFEST_FILE,
    ManifestError,
    ObsoleteCopy,
    expected_manifest,
    obsolete_copies,
    read_manifest,
    render,
)
from standards.project_config import Tracker, load_project
from standards.shared import (
    AGENTS_FILE,
    base_block,
    copied_files,
    is_origin,
    read,
    shared_root,
    shared_text,
    unsafe_destinations,
    with_block,
)

_ORIGIN_NOTE = "This is agent-standards: it holds the originals, nothing to sync."
EXIT_OK = 0
EXIT_CHANGES = 1
EXIT_UNSAFE_PATH = 2
EXIT_INVALID_BLOCK = 3
EXIT_INVALID_MANIFEST = 4
EXIT_EDITED_OBSOLETE = 5


@dataclass
class Plan:
    """What a sync changes: files to write (path to text), copies to delete,
    and edited obsolete copies it leaves for the owner."""

    writes: dict[str, str] = field(default_factory=dict)
    removals: list[str] = field(default_factory=list)
    kept: list[ObsoleteCopy] = field(default_factory=list)


def repository_tracker(repo: Path) -> Tracker | None:
    """The tracker in project.yml, or None while it is missing or invalid
    (the drift check reports that)."""
    project, _ = load_project(repo)
    return project.tracker if project else None


def planned_writes(repo: Path, copies: list[str]) -> dict[str, str]:
    """The files whose content differs from this version, with their new text."""
    root = shared_root()
    writes = {}
    for name in copies:
        original = shared_text(root, name)
        if read(repo / name) != original:
            writes[name] = original
    agents = read(repo / AGENTS_FILE) or ""
    updated = with_block(agents, base_block(root))
    if updated != agents:
        writes[AGENTS_FILE] = updated
    return writes


def plan_sync(repo: Path, copies: list[str], obsolete: list[ObsoleteCopy]) -> Plan:
    """Everything the sync would change. Raises ValueError on an invalid
    `AGENTS.md` block."""
    root = shared_root()
    plan = Plan(writes=planned_writes(repo, copies))
    plan.removals = [copy.path for copy in obsolete if not copy.edited]
    plan.kept = [copy for copy in obsolete if copy.edited]
    texts = {name: shared_text(root, name) for name in copies}
    manifest = render(expected_manifest(texts, plan.kept))
    if read(repo / MANIFEST_FILE) != manifest:
        plan.writes[MANIFEST_FILE] = manifest
    return plan


def _write(repo: Path, name: str, text: str, check: bool) -> None:
    if check:
        print(f"would update {name}")
        return
    target = repo / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")
    print(f"updated {name}")


def _apply(repo: Path, plan: Plan, check: bool) -> None:
    """Write the copies, delete the obsolete ones, and only then the
    inventory: if a deletion fails, the copy stays recorded and the next
    sync retries it."""
    for name, text in plan.writes.items():
        if name != MANIFEST_FILE:
            _write(repo, name, text, check)
    for name in plan.removals:
        if check:
            print(f"would remove {name}: agent-standards no longer ships it")
            continue
        (repo / name).unlink()
        print(f"removed {name}: agent-standards no longer ships it")
    if MANIFEST_FILE in plan.writes:
        _write(repo, MANIFEST_FILE, plan.writes[MANIFEST_FILE], check)
    for copy in plan.kept:
        print(
            f"kept {copy.path}: agent-standards no longer ships it, but it was "
            f"edited here. Delete it, or remove its line from {MANIFEST_FILE} "
            "to keep it as this project's own file.",
            file=sys.stderr,
        )


def _prepare(repo: Path) -> Plan | int:
    """The plan, or the exit code of the reason the sync refuses to run."""
    root = shared_root()
    copies = copied_files(root, repository_tracker(repo))
    try:
        recorded = read_manifest(repo) or {}
    except ManifestError as error:
        print(f"refusing to sync {MANIFEST_FILE}: {error}", file=sys.stderr)
        return EXIT_INVALID_MANIFEST
    obsolete = obsolete_copies(repo, recorded, set(copied_files(root, None)))
    managed = [*copies, AGENTS_FILE, MANIFEST_FILE, *(c.path for c in obsolete)]
    unsafe = unsafe_destinations(repo, managed)
    for name in unsafe:
        print(f"refusing to sync {name}: unsafe path or symlink", file=sys.stderr)
    if unsafe:
        return EXIT_UNSAFE_PATH
    try:
        return plan_sync(repo, copies, obsolete)
    except ValueError as error:
        print(f"refusing to sync {AGENTS_FILE}: {error}", file=sys.stderr)
        return EXIT_INVALID_BLOCK


def main(argv: list[str] | None = None) -> int:
    """Command line entry point; returns the exit code."""
    parser = argparse.ArgumentParser(
        prog="standards-sync",
        description="Write this version of the shared rules into a repository.",
    )
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument(
        "--check", action="store_true", help="Report what would change; write nothing."
    )
    args = parser.parse_args(argv)
    repo = args.repo.resolve()
    if is_origin(repo):
        print(_ORIGIN_NOTE)
        return EXIT_OK
    plan = _prepare(repo)
    if isinstance(plan, int):
        return plan
    _apply(repo, plan, args.check)
    changed = bool(plan.writes or plan.removals)
    if not changed and not plan.kept:
        print("The shared files are up to date.")
    if plan.kept:
        return EXIT_EDITED_OBSOLETE
    return EXIT_CHANGES if args.check and changed else EXIT_OK
