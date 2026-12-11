"""The upgrade workflow and its caller: SHA-pinned actions, least privilege,
and Dependabot-only triggers (ci.md, "Upgrades")."""

from __future__ import annotations

import re
from pathlib import Path
from typing import cast

import yaml

ROOT = Path(__file__).parents[1]
REUSABLE = ROOT / ".github/workflows/standards-upgrade.yml"
CALLER = ROOT / "templates/.github/workflows/standards-upgrade.yml"
DEPENDABOT = ROOT / "templates/.github/dependabot.yml"
PINNED_USES = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")
CALLER_PIN = (
    "FacundoTripelhorn/agent-standards/.github/workflows/standards-upgrade.yml"
    "@<commit sha>"
)
# PyYAML reads the bare key `on` as the boolean true.
ON = True
UNSAFE_TRIGGERS = {"pull_request_target", "workflow_run"}
DEPENDABOT_BOT = "dependabot[bot]"
READ_ONLY = {"contents": "read"}

Mapping = dict[object, object]


def load(path: Path) -> Mapping:
    return cast(Mapping, yaml.safe_load(path.read_text(encoding="utf-8")))


def steps(workflow: Mapping) -> list[Mapping]:
    jobs = cast(dict[object, Mapping], workflow["jobs"])
    return [
        step
        for job in jobs.values()
        for step in cast(list[Mapping], job.get("steps", []))
    ]


def test_every_action_in_the_reusable_workflow_is_pinned_by_sha() -> None:
    uses = [str(step["uses"]) for step in steps(load(REUSABLE)) if "uses" in step]
    assert uses and all(PINNED_USES.match(use) for use in uses)


def test_both_workflows_start_read_only_and_never_unsafe_triggers() -> None:
    for path in (REUSABLE, CALLER):
        workflow = load(path)
        assert workflow["permissions"] == READ_ONLY
        triggers = cast(Mapping, workflow[ON])
        assert not UNSAFE_TRIGGERS & set(triggers)


def test_the_app_token_can_only_write_contents() -> None:
    [token] = [s for s in steps(load(REUSABLE)) if s.get("id") == "token"]
    inputs = cast(Mapping, token["with"])
    granted = {key for key in inputs if str(key).startswith("permission-")}
    assert granted == {"permission-contents"}
    assert inputs["permission-contents"] == "write"


def test_the_caller_runs_only_for_dependabot_or_by_hand() -> None:
    job = cast(dict[object, Mapping], load(CALLER)["jobs"])["upgrade"]
    condition = str(job["if"])
    assert condition.count(DEPENDABOT_BOT) == 2
    assert "workflow_dispatch" in condition
    assert job["uses"] == CALLER_PIN


def test_the_caller_passes_the_secrets_the_reusable_workflow_needs() -> None:
    call = cast(Mapping, cast(Mapping, load(REUSABLE)[ON])["workflow_call"])
    needed = set(cast(Mapping, call["secrets"]))
    job = cast(dict[object, Mapping], load(CALLER)["jobs"])["upgrade"]
    assert set(cast(Mapping, job["secrets"])) == needed


def test_agent_standards_has_its_own_dependabot_group_first() -> None:
    [actions] = [
        update
        for update in cast(list[Mapping], load(DEPENDABOT)["updates"])
        if update["package-ecosystem"] == "github-actions"
    ]
    groups = list(cast(Mapping, actions["groups"]))
    assert groups[0] == "agent-standards"
    group = cast(Mapping, cast(Mapping, actions["groups"])["agent-standards"])
    assert "update-types" not in group
