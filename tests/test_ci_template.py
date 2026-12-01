"""The Unity jobs in the CI template never let a check that could not run
look like a pass, and skip `test` only on a documentation-only change (ci.md,
"CI is the source of truth")."""

from __future__ import annotations

import os
import re
import subprocess
import textwrap
from collections.abc import Callable
from pathlib import Path

import pytest
import yaml

from conftest import Repo

TEMPLATE = Path(__file__).parents[1] / "templates/.github/workflows/ci.yml"
# The Unity jobs are commented out at the end of the template.
UNITY_BLOCK_START = "#   changes:"
COMMENT_PREFIX = "#"
PINNED_USES = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")
GAMECI_ACTION = "game-ci/unity-test-runner@"
TEST_JOB = "test"
CHECK_JOB = "check"
CHANGES_JOB = "changes"
# Jobs that run on every change: no `needs:`, no `if:`.
EVERY_CHANGE_JOBS = ("standards", "build")
ALWAYS = "always()"
SECRET_REFERENCE = re.compile(r"\$\{\{\s*secrets\.(\w+)\s*\}\}")
SECRET_IN_CONDITION = "secrets."
# GameCI posts a check run with this token, which needs `checks: write`.
GAMECI_TOKEN_INPUT = "githubToken"
NO_TOKEN = ""
PERMISSIONS = "permissions"
CHECKS_PERMISSION = "checks"
WRITE = "write"
PRESENT = "set"
PASSED = 0
FAILED = 1
# needs.<job>.result values (GitHub Actions)
SUCCESS = "success"
FAILURE = "failure"
SKIPPED = "skipped"
CANCELLED = "cancelled"
# The expressions `check` reads, and the docs_only values `changes` writes.
TEST_RESULT_EXPRESSION = "${{ needs.test.result }}"
DOCS_ONLY_EXPRESSION = "${{ needs.changes.outputs.docs_only }}"
DOCS_ONLY = "true"
NOT_DOCS_ONLY = "false"
NO_OUTPUT = ""
# The test job's condition: skipped only on the docs_only output.
TEST_CONDITION = "${{ !cancelled() && needs.changes.outputs.docs_only != 'true' }}"
CLASSIFIER_STEP_ID = "paths"
DOCS_ONLY_OUTPUT = "docs_only"
CLASSIFIER_OUTPUT_EXPRESSION = "${{ steps.paths.outputs.docs_only }}"
# How a job condition reads the classifier's output.
CLASSIFIER_OUTPUT = "needs.changes.outputs"
CHECKOUT_ACTION = "actions/checkout@"
FULL_HISTORY = 0
# Workflow-level filters that leave a required check pending (ci.md).
PATH_FILTERS = ("paths", "paths-ignore")
# GitHub event names and refs the classifier reads.
PULL_REQUEST = "pull_request"
PUSH = "push"
MANUAL = "workflow_dispatch"
BRANCH_REF = "refs/heads/main"
TAG_REF = "refs/tags/v1.0.0"
PR_REF = "refs/pull/1/merge"
ZERO_SHA = "0" * 40
UNKNOWN_SHA = "1" * 40
# Values the scripts compare: each appears only on its `readonly` line.
# Message lines (echo, comments, reason and decision text) are not covered.
COMPARED_VALUE = re.compile(r"\b(pull_request|push|success|skipped|true|false)\b")
DEFINITION_LINE = re.compile(r"^\s*readonly ")
MESSAGE_LINE = re.compile(r"^\s*(echo |#|reason=|decision=)")
# Stands for the base commit in a parameter list, filled in by the test.
BASE_COMMIT = "<base>"
# The expressions and runner variables the classifier reads and writes.
EVENT_NAME_EXPRESSION = "${{ github.event_name }}"
PR_BASE_EXPRESSION = "${{ github.event.pull_request.base.sha }}"
PUSH_BEFORE_EXPRESSION = "${{ github.event.before }}"
REF_VARIABLE = "GITHUB_REF"
OUTPUT_VARIABLE = "GITHUB_OUTPUT"
SUMMARY_VARIABLE = "GITHUB_STEP_SUMMARY"
# Words of the reason the classifier writes to the step summary.
UNKNOWN_BASE_REASON = "unknown base"
EMPTY_DIFF_REASON = "the diff is empty"


def unity_jobs() -> dict[str, dict[str, object]]:
    text = TEMPLATE.read_text(encoding="utf-8")
    block = text[text.index(UNITY_BLOCK_START) :]
    lines = [line.removeprefix(COMMENT_PREFIX) for line in block.splitlines()]
    jobs = yaml.safe_load(textwrap.dedent("\n".join(lines)))
    assert isinstance(jobs, dict)
    return jobs


def steps(job: str) -> list[dict[str, object]]:
    found = unity_jobs()[job]["steps"]
    assert isinstance(found, list)
    return found


def gameci_step() -> dict[str, object]:
    [runner] = [
        step
        for step in steps(TEST_JOB)
        if str(step.get("uses", "")).startswith(GAMECI_ACTION)
    ]
    return runner


def gameci_secrets() -> list[str]:
    """The secrets the GameCI step reads, by name."""
    env = gameci_step()["env"]
    assert isinstance(env, dict)
    names = []
    for value in env.values():
        match = SECRET_REFERENCE.fullmatch(str(value))
        assert match, value
        names.append(match.group(1))
    return names


def run_secret_step(env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    script = str(steps(TEST_JOB)[0]["run"])
    clean = {key: value for key, value in os.environ.items() if key not in env}
    return subprocess.run(
        ["bash", "-c", script],
        env={**clean, **env},
        capture_output=True,
        text=True,
        check=False,
    )


def test_every_action_is_pinned_to_a_commit() -> None:
    for job in unity_jobs():
        for step in steps(job):
            if "uses" in step:
                assert PINNED_USES.match(str(step["uses"]))


def test_no_job_or_step_is_skipped_on_a_secret() -> None:
    for name, job in unity_jobs().items():
        assert SECRET_IN_CONDITION not in str(job.get("if", "")), name
        for step in steps(name):
            assert SECRET_IN_CONDITION not in str(step.get("if", "")), name


def test_gameci_does_not_post_a_check_run_it_has_no_permission_for() -> None:
    inputs = gameci_step().get("with", {})
    assert isinstance(inputs, dict)
    job_permissions = unity_jobs()[TEST_JOB].get(PERMISSIONS, {})
    assert isinstance(job_permissions, dict)
    can_write_checks = job_permissions.get(CHECKS_PERMISSION) == WRITE
    assert inputs.get(GAMECI_TOKEN_INPUT) == NO_TOKEN or can_write_checks


def test_the_first_test_step_checks_every_secret_gameci_needs() -> None:
    first = steps(TEST_JOB)[0]
    assert "uses" not in first
    env = first["env"]
    assert isinstance(env, dict)
    assert sorted(env) == sorted(gameci_secrets())


def test_a_missing_secret_fails_and_is_named() -> None:
    names = gameci_secrets()
    present = dict.fromkeys(names, PRESENT)
    assert run_secret_step(present).returncode == PASSED
    for missing in names:
        result = run_secret_step({**present, missing: ""})
        assert result.returncode == FAILED
        assert f"The {missing} secret is missing" in result.stdout


def run_check(test_result: str, docs_only: str) -> int:
    """Run `check`'s script with the values GitHub would put in its env."""
    step = check_step()
    env = step["env"]
    assert isinstance(env, dict)
    values = {TEST_RESULT_EXPRESSION: test_result, DOCS_ONLY_EXPRESSION: docs_only}
    resolved = {name: values[str(expression)] for name, expression in env.items()}
    outcome = subprocess.run(
        ["bash", "-c", str(step["run"])],
        env={**os.environ, **resolved},
        capture_output=True,
        text=True,
        check=False,
    )
    return outcome.returncode


def test_check_runs_after_test_and_changes_even_when_they_are_skipped() -> None:
    check = unity_jobs()[CHECK_JOB]
    assert check["needs"] == [CHANGES_JOB, TEST_JOB]
    assert check["if"] == ALWAYS


@pytest.mark.parametrize(
    ("test_result", "docs_only", "code"),
    [
        (SUCCESS, NOT_DOCS_ONLY, PASSED),
        (SUCCESS, DOCS_ONLY, PASSED),
        (SUCCESS, NO_OUTPUT, PASSED),
        (SKIPPED, DOCS_ONLY, PASSED),
        (SKIPPED, NOT_DOCS_ONLY, FAILED),
        (SKIPPED, NO_OUTPUT, FAILED),
        (FAILURE, NOT_DOCS_ONLY, FAILED),
        (FAILURE, DOCS_ONLY, FAILED),
        (CANCELLED, NOT_DOCS_ONLY, FAILED),
        (CANCELLED, DOCS_ONLY, FAILED),
    ],
)
def test_check_passes_only_on_success_or_a_docs_only_skip(
    test_result: str, docs_only: str, code: int
) -> None:
    assert run_check(test_result, docs_only) == code


def test_standards_and_build_run_on_every_change() -> None:
    workflow = yaml.safe_load(TEMPLATE.read_text(encoding="utf-8"))
    for name in EVERY_CHANGE_JOBS:
        job = workflow["jobs"][name]
        assert "needs" not in job, name
        assert "if" not in job, name


def test_no_workflow_level_path_filter() -> None:
    workflow = yaml.safe_load(TEMPLATE.read_text(encoding="utf-8"))
    # PyYAML reads the `on:` key as the boolean True.
    for event in workflow[True].values():
        for name in PATH_FILTERS:
            assert name not in (event or {}), name


def test_test_is_skipped_only_on_the_docs_only_output() -> None:
    test = unity_jobs()[TEST_JOB]
    assert test["needs"] == CHANGES_JOB
    assert test["if"] == TEST_CONDITION


def test_only_test_is_skipped_on_the_classifier_output() -> None:
    workflow = yaml.safe_load(TEMPLATE.read_text(encoding="utf-8"))
    jobs = {**workflow["jobs"], **unity_jobs()}
    reading = [
        name
        for name, job in jobs.items()
        if CLASSIFIER_OUTPUT in str(job.get("if", ""))
    ]
    assert reading == [TEST_JOB]


def test_changes_reads_the_full_history_and_exports_the_classifier() -> None:
    changes = unity_jobs()[CHANGES_JOB]
    [checkout] = [
        step
        for step in steps(CHANGES_JOB)
        if str(step.get("uses", "")).startswith(CHECKOUT_ACTION)
    ]
    assert checkout["with"] == {"fetch-depth": FULL_HISTORY}
    assert changes["outputs"] == {DOCS_ONLY_OUTPUT: CLASSIFIER_OUTPUT_EXPRESSION}


def classifier_step() -> dict[str, object]:
    [step] = [s for s in steps(CHANGES_JOB) if s.get("id") == CLASSIFIER_STEP_ID]
    return step


def classify(
    repo: Repo, tmp_path: Path, event: str, ref: str, base: str
) -> tuple[str, str]:
    """Run the classifier in `repo` as GitHub would; return its output and
    step summary. `base` is the pull request's base or the push's before."""
    step = classifier_step()
    env = step["env"]
    assert isinstance(env, dict)
    values = {
        EVENT_NAME_EXPRESSION: event,
        PR_BASE_EXPRESSION: base if event == PULL_REQUEST else NO_OUTPUT,
        PUSH_BEFORE_EXPRESSION: base if event == PUSH else NO_OUTPUT,
    }
    output = tmp_path / "output"
    summary = tmp_path / "summary"
    resolved = {name: values[str(expression)] for name, expression in env.items()}
    subprocess.run(
        ["bash", "-c", str(step["run"])],
        cwd=repo.root,
        env={
            **os.environ,
            **resolved,
            REF_VARIABLE: ref,
            OUTPUT_VARIABLE: str(output),
            SUMMARY_VARIABLE: str(summary),
        },
        capture_output=True,
        text=True,
        check=True,
    )
    lines = output.read_text(encoding="utf-8").splitlines()
    [line] = [line for line in lines if line.startswith(f"{DOCS_ONLY_OUTPUT}=")]
    return line.split("=", 1)[1], summary.read_text(encoding="utf-8")


@pytest.fixture
def history(tmp_path: Path) -> Repo:
    """A repository with a base commit holding docs, code and Assets."""
    created = Repo(tmp_path / "repo")
    created.write("README.md", "# Project\n")
    created.write("docs/design.md", "# Design\n")
    created.write("Assets/Game/Notes.md", "# Read by the tests\n")
    created.write("Assets/Game/Player.cs", "class Player {}\n")
    created.write(".github/workflows/ci.yml", "name: CI\n")
    return created


def change(repo: Repo, writes: dict[str, str], deletes: tuple[str, ...] = ()) -> None:
    for path, content in writes.items():
        repo.write(path, content)
    for path in deletes:
        (repo.root / path).unlink()
    repo.commit()


@pytest.mark.parametrize(
    ("writes", "deletes", "expected"),
    [
        pytest.param(
            {"README.md": "# New\n", "docs/new.md": "# New\n"},
            (),
            DOCS_ONLY,
            id="markdown",
        ),
        pytest.param(
            {"docs/renamed.md": "# Design\n"},
            ("docs/design.md",),
            DOCS_ONLY,
            id="markdown-renamed-to-markdown",
        ),
        pytest.param({}, ("README.md",), DOCS_ONLY, id="markdown-deleted"),
        pytest.param(
            {"Assets/Game/Notes.md": "# Changed\n"},
            (),
            NOT_DOCS_ONLY,
            id="markdown-under-assets",
        ),
        pytest.param({"docs/notes.txt": "x\n"}, (), NOT_DOCS_ONLY, id="not-markdown"),
        pytest.param(
            {"README.md": "# New\n", "Assets/Game/Player.cs": "class P {}\n"},
            (),
            NOT_DOCS_ONLY,
            id="markdown-and-code",
        ),
        pytest.param(
            {"docs/design.txt": "# Design\n"},
            ("docs/design.md",),
            NOT_DOCS_ONLY,
            id="markdown-renamed-to-text",
        ),
        pytest.param(
            {"docs/ci.md": "name: CI\n"},
            (".github/workflows/ci.yml",),
            NOT_DOCS_ONLY,
            id="workflow-renamed-to-markdown",
        ),
    ],
)
def test_classifier_on_a_pull_request(
    history: Repo,
    tmp_path: Path,
    writes: dict[str, str],
    deletes: tuple[str, ...],
    expected: str,
) -> None:
    base = history.commit("base")
    change(history, writes, deletes)
    docs_only, summary = classify(history, tmp_path, PULL_REQUEST, PR_REF, base)
    assert docs_only == expected
    assert summary.strip()


def test_classifier_on_a_push_to_a_branch(history: Repo, tmp_path: Path) -> None:
    before = history.commit("base")
    change(history, {"README.md": "# New\n"})
    docs_only, _ = classify(history, tmp_path, PUSH, BRANCH_REF, before)
    assert docs_only == DOCS_ONLY


@pytest.mark.parametrize(
    ("event", "ref", "base"),
    [
        (PUSH, TAG_REF, BASE_COMMIT),  # a tag
        (MANUAL, BRANCH_REF, BASE_COMMIT),  # a manual run
        (PUSH, BRANCH_REF, ZERO_SHA),  # the first push of a branch
        (PULL_REQUEST, PR_REF, NO_OUTPUT),  # no base in the event
        (PULL_REQUEST, PR_REF, UNKNOWN_SHA),  # a base that is not in the clone
    ],
)
def test_classifier_runs_the_tests_without_a_known_base(
    history: Repo, tmp_path: Path, event: str, ref: str, base: str
) -> None:
    before = history.commit("base")
    change(history, {"README.md": "# New\n"})
    known = base.replace(BASE_COMMIT, before)
    docs_only, summary = classify(history, tmp_path, event, ref, known)
    assert docs_only == NOT_DOCS_ONLY
    assert UNKNOWN_BASE_REASON in summary


def test_classifier_runs_the_tests_on_an_empty_diff(
    history: Repo, tmp_path: Path
) -> None:
    base = history.commit("base")
    history.commit("empty")
    docs_only, summary = classify(history, tmp_path, PULL_REQUEST, PR_REF, base)
    assert docs_only == NOT_DOCS_ONLY
    assert EMPTY_DIFF_REASON in summary


def check_step() -> dict[str, object]:
    [step] = steps(CHECK_JOB)
    return step


@pytest.mark.parametrize(
    "script",
    [
        pytest.param(classifier_step, id="classifier"),
        pytest.param(check_step, id="check"),
    ],
)
def test_scripts_compare_named_values_only(
    script: Callable[[], dict[str, object]],
) -> None:
    bare = [
        line
        for line in str(script()["run"]).splitlines()
        if COMPARED_VALUE.search(line)
        and not DEFINITION_LINE.match(line)
        and not MESSAGE_LINE.match(line)
    ]
    assert bare == []
