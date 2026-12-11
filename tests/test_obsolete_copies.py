"""Copies of shared files that agent-standards removed or renamed: the
inventory `standards-sync` keeps, and how the sync and the drift check use it."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from conftest import Repo
from standards.check_shared import check_shared_copies
from standards.manifest import MANIFEST_FILE, ManifestError, digest, parse
from standards.project_config import load_project
from standards.shared import (
    BASE_FILE,
    ISSUE_TEMPLATE,
    PR_TEMPLATE,
    copied_files,
    shared_root,
    shared_text,
)
from standards.sync import (
    EXIT_CHANGES,
    EXIT_EDITED_OBSOLETE,
    EXIT_INVALID_MANIFEST,
    EXIT_OK,
    EXIT_UNSAFE_PATH,
)
from standards.sync import main as sync

OLD = "docs/agent/rules/security.md"
NEW = "docs/agent/rules/safety.md"
PROJECT_OWNED = "docs/agent/rules/our-own.md"


@pytest.fixture
def next_release(tmp_path: Path) -> Path:
    """A copy of the originals, standing in for a later agent-standards that
    the test edits; the sync and the check read it once `use` points them there."""
    root = tmp_path / "next"
    for name in [BASE_FILE, *copied_files(shared_root(), None)]:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(shared_root() / name, root / name)
    return root


def use(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for module in ("standards.sync", "standards.check_shared"):
        monkeypatch.setattr(f"{module}.shared_root", lambda: root)


@pytest.fixture
def renamed(next_release: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The next release renames security.md to safety.md."""
    (next_release / OLD).rename(next_release / NEW)
    use(next_release, monkeypatch)
    return next_release


def drift(repo: Repo) -> list[tuple[str, str]]:
    project, _ = load_project(repo.root)
    return sorted(
        (f.path or "", f.message) for f in check_shared_copies(repo.root, project)
    )


def paths(repo: Repo) -> list[str]:
    return [path for path, _ in drift(repo)]


def test_sync_records_every_copy_it_writes(repo: Repo) -> None:
    recorded = parse((repo.root / MANIFEST_FILE).read_text())
    assert OLD in recorded and PR_TEMPLATE in recorded and ISSUE_TEMPLATE in recorded
    text = (repo.root / OLD).read_text()
    assert recorded[OLD] == digest(text)
    assert paths(repo) == []


def test_a_renamed_rule_is_reported_then_removed(repo: Repo, renamed: Path) -> None:
    assert paths(repo) == [MANIFEST_FILE, NEW, OLD]
    assert sync(["--repo", str(repo.root), "--check"]) == EXIT_CHANGES
    assert (repo.root / OLD).is_file()
    assert sync(["--repo", str(repo.root)]) == EXIT_OK
    assert not (repo.root / OLD).exists()
    assert (repo.root / NEW).read_text() == shared_text(renamed, NEW)
    assert OLD not in parse((repo.root / MANIFEST_FILE).read_text())
    assert paths(repo) == []
    assert sync(["--repo", str(repo.root), "--check"]) == EXIT_OK


def test_a_removed_rule_is_removed(
    repo: Repo, next_release: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (next_release / OLD).unlink()
    use(next_release, monkeypatch)
    [message] = [text for path, text in drift(repo) if path == OLD]
    assert "no longer ships" in message and "removed or renamed" in message
    assert sync(["--repo", str(repo.root)]) == EXIT_OK
    assert not (repo.root / OLD).exists()
    assert paths(repo) == []


def test_a_failed_removal_stays_recorded_for_the_next_sync(
    repo: Repo, renamed: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def locked(path: Path, missing_ok: bool = False) -> None:
        raise PermissionError(f"{path} is locked")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", locked)
        with pytest.raises(PermissionError):
            sync(["--repo", str(repo.root)])
    assert (repo.root / OLD).is_file()
    assert OLD in parse((repo.root / MANIFEST_FILE).read_text())
    assert sync(["--repo", str(repo.root)]) == EXIT_OK
    assert not (repo.root / OLD).exists()
    assert paths(repo) == []


def test_an_edited_obsolete_copy_is_kept_and_reported(
    repo: Repo, renamed: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (repo.root / OLD).write_text("our notes\n")
    assert sync(["--repo", str(repo.root)]) == EXIT_EDITED_OBSOLETE
    assert (repo.root / OLD).read_text() == "our notes\n"
    assert "kept docs/agent/rules/security.md" in capsys.readouterr().err
    assert OLD in parse((repo.root / MANIFEST_FILE).read_text())
    [(path, message)] = drift(repo)
    assert path == OLD and "edited here" in message
    # Repeating the sync changes nothing and keeps reporting it.
    before = (repo.root / MANIFEST_FILE).read_text()
    assert sync(["--repo", str(repo.root)]) == EXIT_EDITED_OBSOLETE
    assert (repo.root / MANIFEST_FILE).read_text() == before


@pytest.mark.parametrize("resolution", ["delete", "keep"])
def test_the_owner_resolves_an_edited_obsolete_copy(
    repo: Repo, renamed: Path, resolution: str
) -> None:
    (repo.root / OLD).write_text("our notes\n")
    sync(["--repo", str(repo.root)])
    manifest = repo.root / MANIFEST_FILE
    if resolution == "delete":
        (repo.root / OLD).unlink()
    else:
        lines = manifest.read_text().splitlines(keepends=True)
        manifest.write_text("".join(line for line in lines if OLD not in line))
    assert sync(["--repo", str(repo.root)]) == EXIT_OK
    assert paths(repo) == []
    assert (repo.root / OLD).exists() is (resolution == "keep")


def test_an_obsolete_copy_that_is_not_utf8_is_kept(repo: Repo, renamed: Path) -> None:
    content = "our notes\n".encode("utf-16")
    (repo.root / OLD).write_bytes(content)
    assert sync(["--repo", str(repo.root)]) == EXIT_EDITED_OBSOLETE
    assert (repo.root / OLD).read_bytes() == content
    [(path, message)] = drift(repo)
    assert path == OLD and "edited here" in message


def test_project_owned_files_in_a_shared_folder_are_never_touched(
    repo: Repo, renamed: Path
) -> None:
    repo.write(PROJECT_OWNED, "our rule\n")
    assert sync(["--repo", str(repo.root)]) == EXIT_OK
    assert (repo.root / PROJECT_OWNED).read_text() == "our rule\n"
    assert paths(repo) == []


def test_unchanged_copies_and_windows_line_endings(repo: Repo, renamed: Path) -> None:
    for name in (OLD, MANIFEST_FILE):
        path = repo.root / name
        path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    assert sync(["--repo", str(repo.root)]) == EXIT_OK
    assert not (repo.root / OLD).exists()
    assert paths(repo) == []


def test_a_linear_repository_keeps_its_issue_template(repo: Repo) -> None:
    project = (repo.root / "project.yml").read_text()
    repo.write("project.yml", project.replace("tracker: github", "tracker: linear"))
    assert sync(["--repo", str(repo.root)]) == EXIT_OK
    assert (repo.root / ISSUE_TEMPLATE).is_file()
    assert ISSUE_TEMPLATE not in parse((repo.root / MANIFEST_FILE).read_text())
    assert paths(repo) == []


@pytest.mark.parametrize(
    "line",
    [
        "not a hash line",
        f"{'a' * 64}  ../outside.md",
        f"{'a' * 64}  /etc/passwd",
        f"{'a' * 64}  docs\\agent\\rules\\x.md",
        f"{'a' * 64}  AGENTS.md",
        f"{'a' * 64}  docs/./x.md",
    ],
)
def test_an_invalid_inventory_deletes_nothing(
    repo: Repo, renamed: Path, line: str
) -> None:
    manifest = repo.root / MANIFEST_FILE
    manifest.write_text(manifest.read_text() + line + "\n")
    with pytest.raises(ManifestError):
        parse(manifest.read_text())
    assert sync(["--repo", str(repo.root)]) == EXIT_INVALID_MANIFEST
    assert (repo.root / OLD).is_file()
    assert not (repo.root / NEW).exists()
    [message] = [text for path, text in drift(repo) if path == MANIFEST_FILE]
    assert "Invalid" in message


def test_an_inventory_that_is_not_utf8_deletes_nothing(
    repo: Repo, renamed: Path
) -> None:
    manifest = repo.root / MANIFEST_FILE
    manifest.write_bytes(manifest.read_text().encode("utf-16"))
    assert sync(["--repo", str(repo.root)]) == EXIT_INVALID_MANIFEST
    assert (repo.root / OLD).is_file()
    [message] = [text for path, text in drift(repo) if path == MANIFEST_FILE]
    assert "Invalid" in message and "UTF-8" in message


def test_a_duplicate_entry_is_invalid() -> None:
    entry = f"{'a' * 64}  docs/agent/rules/x.md\n"
    with pytest.raises(ManifestError, match="repeats"):
        parse(entry * 2)


def test_a_missing_inventory_is_drift_and_sync_writes_it(repo: Repo) -> None:
    (repo.root / MANIFEST_FILE).unlink()
    assert paths(repo) == [MANIFEST_FILE]
    assert sync(["--repo", str(repo.root)]) == EXIT_OK
    assert paths(repo) == []


def test_an_obsolete_copy_behind_a_symlink_is_never_followed(
    repo: Repo, renamed: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    outside = tmp_path_factory.mktemp("outside") / "victim.md"
    outside.write_text((repo.root / OLD).read_text())
    (repo.root / OLD).unlink()
    (repo.root / OLD).symlink_to(outside)
    assert sync(["--repo", str(repo.root)]) == EXIT_UNSAFE_PATH
    assert outside.is_file()
    assert (repo.root / OLD).is_symlink()
    assert any("symlink" in message for path, message in drift(repo) if path == OLD)


def test_a_symlinked_inventory_is_refused(
    repo: Repo, tmp_path_factory: pytest.TempPathFactory
) -> None:
    outside = tmp_path_factory.mktemp("outside") / "manifest"
    outside.write_text((repo.root / MANIFEST_FILE).read_text())
    (repo.root / MANIFEST_FILE).unlink()
    (repo.root / MANIFEST_FILE).symlink_to(outside)
    assert sync(["--repo", str(repo.root)]) == EXIT_UNSAFE_PATH
    [(path, message)] = drift(repo)
    assert path == MANIFEST_FILE and "symlink" in message
