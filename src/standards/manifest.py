"""The inventory of the copies `standards-sync` wrote into a repository.

`standards-sync` records each copy it writes in `MANIFEST_FILE`, with the
sha256 of the text it wrote. A recorded copy that this version no longer
ships was removed or renamed in agent-standards: it is obsolete. If its text
still matches the recorded hash, nobody edited it and the sync deletes it.
If it was edited, or the inventory cannot be read, nothing is deleted and the
owner decides. A file that was never recorded is never touched.

The format is `sha256sum`'s, so `sha256sum -c` can verify it by hand.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from standards.shared import AGENTS_FILE, LF, read

MANIFEST_FILE = ".github/agent-standards.sha256"
_COMMENT = "#"
_HEADER = (
    "# Written by standards-sync: the shared copies it manages and the sha256 "
    "of their text.\n"
    "# Do not edit it, except to remove the line of an obsolete copy you keep "
    "as your own file.\n"
)
_ENTRY = re.compile(r"([0-9a-f]{64})  (\S.*)")
_SEPARATOR = "  "
_ENCODING = "utf-8"
_PARENT = ".."
# Paths the inventory may never name: they are not whole-file copies.
_NEVER_RECORDED = frozenset({AGENTS_FILE, MANIFEST_FILE})


class ManifestError(ValueError):
    """The inventory cannot be trusted, so nothing it names is deleted."""


@dataclass(frozen=True)
class ObsoleteCopy:
    """A recorded copy that this version no longer ships, still on disk."""

    path: str
    edited: bool
    recorded_hash: str


def digest(text: str) -> str:
    """The hash of a copy's normalized text."""
    return hashlib.sha256(text.encode(_ENCODING)).hexdigest()


def _valid_path(name: str) -> bool:
    path = PurePosixPath(name)
    return (
        "\\" not in name
        and not path.is_absolute()
        and _PARENT not in path.parts
        and str(path) == name
        and name not in _NEVER_RECORDED
    )


def parse(text: str) -> dict[str, str]:
    """The recorded paths and hashes. Raises ManifestError on any line that is
    not a comment or a well-formed entry with a safe, relative path."""
    entries: dict[str, str] = {}
    for number, line in enumerate(text.split(LF), start=1):
        if not line or line.startswith(_COMMENT):
            continue
        match = _ENTRY.fullmatch(line)
        if match is None:
            raise ManifestError(f"line {number} is not `<sha256>  <path>`")
        hash_, name = match.groups()
        if not _valid_path(name):
            raise ManifestError(f"line {number} names an unsafe path: {name}")
        if name in entries:
            raise ManifestError(f"line {number} repeats {name}")
        entries[name] = hash_
    return entries


def read_manifest(repo: Path) -> dict[str, str] | None:
    """The repository's inventory, or None if it has none yet."""
    try:
        text = read(repo / MANIFEST_FILE)
    except UnicodeDecodeError as error:
        raise ManifestError(f"it is not UTF-8 text ({error.reason})") from error
    return None if text is None else parse(text)


def render(entries: dict[str, str]) -> str:
    """The inventory's text, sorted so the same copies give the same file."""
    lines = [f"{entries[name]}{_SEPARATOR}{name}{LF}" for name in sorted(entries)]
    return _HEADER + "".join(lines)


def _decoded(path: Path) -> str | None:
    """A copy's text, or None if it is not UTF-8: then it cannot match the
    recorded hash, so it counts as edited and is kept."""
    try:
        return read(path)
    except UnicodeDecodeError:
        return None


def obsolete_copies(
    repo: Path, recorded: dict[str, str], shipped: set[str]
) -> list[ObsoleteCopy]:
    """Recorded copies this version does not ship that are still in `repo`.
    `shipped` is every file this version can write, for any tracker, so a
    copy is obsolete only when agent-standards removed or renamed it."""
    obsolete = []
    for name in sorted(set(recorded) - shipped):
        path = repo / name
        if not path.is_file() and not path.is_symlink():
            continue
        text = None if path.is_symlink() else _decoded(path)
        edited = text is None or digest(text) != recorded[name]
        obsolete.append(ObsoleteCopy(name, edited, recorded[name]))
    return obsolete


def expected_manifest(
    copies: dict[str, str], kept: list[ObsoleteCopy]
) -> dict[str, str]:
    """The inventory after a sync: this version's copies (path to text), and
    the edited obsolete copies the sync left for the owner, so they are still
    reported until the owner resolves them."""
    entries = {name: digest(text) for name, text in copies.items()}
    entries.update({copy.path: copy.recorded_hash for copy in kept})
    return entries
