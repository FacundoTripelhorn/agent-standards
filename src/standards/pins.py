"""The agent-standards commit a repository's workflows pin.

The action and `setup-just` must name the same full commit SHA: the shared
copies come from that commit, so CI and the copies agree (ci.md). Any other
reference to agent-standards, such as a reusable workflow, is not a pin of
the copies and is ignored here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from standards.shared import ACTION_REPOSITORY

WORKFLOWS_GLOB = ".github/workflows/*.y*ml"
SETUP_JUST = f"{ACTION_REPOSITORY}/setup-just"
# The references whose commit the shared copies must match.
PINNED_REFERENCES = frozenset({ACTION_REPOSITORY, SETUP_JUST})
FULL_SHA = re.compile(r"[0-9a-f]{40}")
# A workflow step's uses declaration, not a comment or arbitrary text.
_USES = re.compile(r"""(?:-\s*)?uses:\s*['"]?([^'"\s@]+)@([^'"\s]+?)['"]?(?:\s+#.*)?""")


class PinProblem(StrEnum):
    """Why the workflows do not name one commit for the copies."""

    MISSING = "No workflow uses the agent-standards action."
    NOT_SHA = "An agent-standards pin is not a full 40-character commit SHA."
    CONFLICT = "The agent-standards pins name different commits."


@dataclass(frozen=True)
class Pin:
    """One `uses:` of the action or `setup-just`: where it is and its ref."""

    workflow: str
    line: int
    reference: str
    ref: str


def read_pins(repo: Path) -> list[Pin]:
    """Every pin of the action and `setup-just` in the repository's workflows."""
    pins = []
    for workflow in sorted(repo.glob(WORKFLOWS_GLOB)):
        text = workflow.read_text(encoding="utf-8")
        for number, line in enumerate(text.splitlines(), start=1):
            match = _USES.fullmatch(line.strip())
            if match and match.group(1) in PINNED_REFERENCES:
                name = workflow.relative_to(repo).as_posix()
                pins.append(Pin(name, number, match.group(1), match.group(2)))
    return pins


def resolve(pins: list[Pin]) -> str | PinProblem:
    """The one commit all pins name, or why there is none."""
    if not pins:
        return PinProblem.MISSING
    if any(not FULL_SHA.fullmatch(pin.ref) for pin in pins):
        return PinProblem.NOT_SHA
    commits = {pin.ref for pin in pins}
    if len(commits) > 1:
        return PinProblem.CONFLICT
    return commits.pop()


def pinned_commit(repo: Path) -> str | PinProblem:
    """The commit the repository's copies must come from, or why there is
    no single one."""
    return resolve(read_pins(repo))
