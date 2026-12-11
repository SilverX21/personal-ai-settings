"""`status`: compare repository components with what is installed. Read-only.

Ownership is never inferred. Only a committed lifecycle receipt (docs/adr/0013) makes a
first-party install "managed"; without one it is "ownership unknown", whatever its name,
content or link target. Receipts are read from an atomic snapshot of the state document;
nothing is locked or written.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from . import fsinspect as fs
from . import ownership
from .state import component_key
from .config import CLAUDE_DIR_ENV, Paths, relative_claude_dir_message, state_dir_problem
from .registries import (KNOWN_LOCK_VERSION, JsonDoc, PluginValues, SettingsView, SkillLock,
                         compare_folder_hashes, folder_hash_kind, read_desired_third_party,
                         read_installed_plugins, read_json_object, read_known_marketplaces,
                         read_settings_view, read_skill_lock)

ATTENTION, INFO = "attention", "info"
SAMPLE = 5
AGENT_READ_LIMIT = 1024 * 1024
THIRD_PARTY_SECTION = "Third-party (desired vs observed)"
LIFECYCLE_SECTION = "Lifecycle state"
HASH_KIND_LABELS = {"git-tree": "git tree SHA-1", "content-sha256": "content SHA-256"}
_FRONT_MATTER_RE = re.compile(r"\A---\n(.*?)^---[ \t]*$", re.DOTALL | re.MULTILINE)
_MODEL_RE = re.compile(r"^model:\s*(\S+)\s*$", re.MULTILINE)


@dataclass
class Finding:
    severity: str
    section: str
    subject: str
    message: str


@dataclass
class StatusReport:
    paths: Paths
    findings: list[Finding] = field(default_factory=list)

    def add(self, severity: str, section: str, subject: str, message: str) -> None:
        self.findings.append(Finding(severity, section, subject, message))

    @property
    def attention(self) -> int:
        return sum(f.severity == ATTENTION for f in self.findings)


@dataclass(frozen=True)
class Observed:
    """Native registries and live settings, each read once per status run."""
    lock: SkillLock
    plugins_doc: JsonDoc
    plugins: set[str]
    marketplaces_doc: JsonDoc
    marketplaces: set[str]
    settings: SettingsView


def read_observed(paths: Paths) -> Observed:
    plugins_doc, plugins = read_installed_plugins(paths.plugins_registry)
    markets_doc, markets = read_known_marketplaces(paths.marketplaces_registry)
    return Observed(read_skill_lock(paths.native_lock), plugins_doc, plugins, markets_doc, markets,
                    read_settings_view(paths.live_settings))


@dataclass(frozen=True)
class Install:
    """One repository component and where it would be installed."""
    name: str
    source: Path
    target: Path
    is_dir: bool


# --- repository components ----------------------------------------------------


def repo_skills(repo: Path) -> list[str]:
    names, _ = fs.list_dir(repo / "skills")
    return [n for n in names if not n.startswith(".")
            and fs.inspect_path(repo / "skills" / n).kind == "dir"
            and fs.inspect_path(repo / "skills" / n / "SKILL.md").kind == "file"]


def repo_agents(repo: Path) -> list[str]:
    names, _ = fs.list_dir(repo / "agents")
    return [n for n in names if n.endswith(".md") and fs.inspect_path(repo / "agents" / n).kind == "file"]


def _sample(items) -> str:
    items = list(items)
    shown = ", ".join(items[:SAMPLE])
    return shown + (f", … (+{len(items) - SAMPLE})" if len(items) > SAMPLE else "")


def _describe_comparison(cmp: fs.Comparison) -> str:
    parts = []
    if cmp.changed:
        parts.append(f"{len(cmp.changed)} changed ({_sample(cmp.changed)})")
    if cmp.only_source:
        parts.append(f"{len(cmp.only_source)} only in repo ({_sample(cmp.only_source)})")
    if cmp.only_installed:
        parts.append(f"{len(cmp.only_installed)} only installed ({_sample(cmp.only_installed)})")
    return "; ".join(parts)


def _check_managed(report: StatusReport, section: str, name: str, receipt: dict) -> None:
    """A receipt exists: report whether the installed object still matches it."""
    check = ownership.check_receipt(report.paths, receipt)
    mode = receipt["mode"]
    if check.status == "intact":
        drift = "; source drift: the repo content changed since install (flows through the link)" \
            if check.source_drift else ""
        report.add(INFO, section, name, f"managed {mode} ({check.detail}){drift}")
    elif check.status == "drift":
        report.add(ATTENTION, section, name, f"managed {mode}, drift: {check.detail}")
    elif check.status == "missing":
        report.add(ATTENTION, section, name, f"managed {mode}, missing: {check.detail}")
    elif check.status == "conflict":
        report.add(ATTENTION, section, name, f"managed {mode}, conflict: {check.detail}")
    else:
        report.add(ATTENTION, section, name, f"managed {mode}, not verified: {check.detail}")


def _check_install(report: StatusReport, section: str, item: Install, native_names: set[str],
                   receipt: dict | None = None) -> None:
    name, source, target, expect_dir = item.name, item.source, item.target, item.is_dir
    if receipt is not None:
        _check_managed(report, section, name, receipt)
        if name in native_names:
            report.add(ATTENTION, "Name collisions", name, "also listed in the native skills lock")
        return
    info = fs.inspect_path(target)
    unknown = "ownership unknown"
    if info.kind == "missing":
        report.add(INFO, section, name, "not installed")
    elif info.kind == "symlink":
        if not info.target_exists:
            report.add(ATTENTION, section, name, f"dangling symlink -> {info.link_target}")
        elif fs.same_location(target, source):
            report.add(INFO, section, name, f"symlink to this repo; content follows the repo ({unknown})")
        else:
            report.add(ATTENTION, section, name, f"symlink points elsewhere -> {info.link_target}")
    elif info.kind == "reparse":
        report.add(ATTENTION, section, name, "reparse point (junction or similar); not inspected")
    elif info.kind == "unreadable":
        report.add(ATTENTION, section, name, f"unreadable: {info.error}")
    elif (info.kind == "dir") != expect_dir or info.kind == "other":
        report.add(ATTENTION, section, name, f"unexpected type at target: {info.kind}")
    else:
        if expect_dir:
            src, dst = fs.tree_signature(source), fs.tree_signature(target)
            cmp = fs.compare_signatures(src.entries, dst.entries, src.truncated or dst.truncated)
        else:
            cmp = fs.compare_signatures({"file": fs.file_signature(source)}, {"file": fs.file_signature(target)})
        kind = "real directory" if expect_dir else "real file"
        if cmp.verdict == "identical":
            report.add(INFO, section, name, f"{kind}, content identical to repo ({unknown})")
        elif cmp.verdict == "line-endings-only":
            report.add(INFO, section, name, f"{kind}, identical except line endings ({unknown})")
        elif cmp.verdict == "incomplete":
            report.add(ATTENTION, section, name, f"{kind}, comparison incomplete (unreadable, special or vanished entry, or too large)")
        else:
            detail = _describe_comparison(cmp) if expect_dir else "content differs"
            report.add(ATTENTION, section, name,
                       f"{kind}, divergent copy — not necessarily unauthorized ({unknown}): {detail}")
    if name in native_names:
        report.add(ATTENTION, "Name collisions", name, "also listed in the native skills lock")


def _check_case_collisions(report: StatusReport, wanted: list[str], present: list[str], where: str) -> None:
    folded: dict[str, list[str]] = {}
    for name in wanted:
        folded.setdefault(name.casefold(), []).append(name)
    for names in folded.values():
        if len(names) > 1:
            report.add(ATTENTION, "Name collisions", " / ".join(names), "repo names differ only by case")
    present_set = set(present)
    for name in present:
        for repo_name in folded.get(name.casefold(), []):
            if name != repo_name and repo_name not in present_set:
                report.add(ATTENTION, "Name collisions", name,
                           f"differs only by case from repo component {repo_name} in {where}")


# --- sections -----------------------------------------------------------------


def _first_party(report: StatusReport, native_names: set[str], receipts: dict[str, dict]) -> None:
    p = report.paths
    skills = repo_skills(p.repo)
    for name in skills:
        _check_install(report, "First-party skills",
                       Install(name, p.repo / "skills" / name, p.claude_skills / name, True), native_names,
                       receipts.get(component_key("skill", name)))
        if fs.inspect_path(p.native_skills / name).kind != "missing":
            report.add(ATTENTION, "Name collisions", name, f"same name exists in {p.native_skills}")
        if fs.inspect_path(p.repo / "skills" / name / ".claude-plugin" / "plugin.json").kind == "file":
            report.add(INFO, "First-party skills", name, f"has a plugin manifest; loads as {name}@skills-dir")
    agents = repo_agents(p.repo)
    for name in agents:
        _check_install(report, "First-party agents",
                       Install(name, p.repo / "agents" / name, p.claude_agents / name, False), set(),
                       receipts.get(component_key("agent", name)))
    installed_skills, err = fs.list_dir(p.claude_skills)
    if err:
        report.add(ATTENTION, "Installed entries", str(p.claude_skills), err)
    installed_agents, err = fs.list_dir(p.claude_agents)
    if err:
        report.add(ATTENTION, "Installed entries", str(p.claude_agents), err)
    _check_case_collisions(report, skills, installed_skills, str(p.claude_skills))
    _check_case_collisions(report, agents, installed_agents, str(p.claude_agents))
    managed_skills = {r["id"] for r in receipts.values() if r["kind"] == "skill"}
    managed_agents = {r["id"] for r in receipts.values() if r["kind"] == "agent"}
    _other_entries(report, installed_skills, installed_agents, set(skills) | managed_skills,
                   set(agents) | managed_agents, native_names)


def _other_entries(report: StatusReport, installed_skills: list[str], installed_agents: list[str],
                   skills: set[str], agents: set[str], native_names: set[str]) -> None:
    p = report.paths
    external, listed_only, unknown = [], [], []
    for name in installed_skills:
        if name in skills or name.startswith("."):
            continue
        info = fs.inspect_path(p.claude_skills / name)
        if name in native_names and info.kind == "symlink" and fs.is_within(p.claude_skills / name, p.native_skills):
            external.append(name)
        elif name in native_names:
            listed_only.append(name)
        else:
            unknown.append(name)
    section = "Other installed skills (not in this repo)"
    if external:
        report.add(INFO, section, "externally managed",
                   f"{len(external)} linked into the native skills directory and listed in its lock "
                   f"(files not verified): {_sample(external)}")
    if listed_only:
        report.add(INFO, section, "listed in native lock",
                   f"{len(listed_only)} not linked into the native skills directory: {_sample(listed_only)}")
    if unknown:
        report.add(INFO, section, "ownership unknown", f"{len(unknown)}: {_sample(unknown)}")
    other_agents = [n for n in installed_agents if n not in agents and not n.startswith(".")]
    if other_agents:
        report.add(INFO, "Other installed agents (not in this repo)", "ownership unknown",
                   f"{len(other_agents)}: {_sample(other_agents)}")


def _third_party(report: StatusReport, obs: Observed) -> None:
    p = report.paths
    lock = obs.lock
    section = THIRD_PARTY_SECTION
    desired = read_desired_third_party(p.repo / "third-party" / "manifest.json")
    if not desired.doc.ok:
        report.add(ATTENTION, section, "third-party/manifest.json", f"desired state {desired.doc.status}"
                   + (f": {desired.doc.error}" if desired.doc.error else ""))
    names = lock.names
    if lock.doc.ok:
        missing = sorted(set(desired.skills) - names)
        extra = sorted(names - set(desired.skills))
        if missing:
            report.add(ATTENTION, section, "skills desired, not observed", f"{len(missing)}: {_sample(missing)}")
        if extra:
            report.add(ATTENTION, section, "skills observed, not desired", f"{len(extra)}: {_sample(extra)}")
        if lock.malformed:
            report.add(ATTENTION, section, "lock entries with an unexpected shape",
                       f"{len(lock.malformed)} (not an object): {_sample(lock.malformed)}")
        _skill_revisions(report, desired.skills, lock)
        folders, _ = fs.list_dir(p.native_skills)
        without_files = sorted(n for n in names if n not in folders)
        unlocked = sorted(n for n in folders if n not in names and not n.startswith("."))
        if without_files:
            report.add(ATTENTION, section, "lock entries without a folder", f"{len(without_files)}: {_sample(without_files)}")
        if unlocked:
            report.add(INFO, section, "native folders without a lock entry (ownership unknown)",
                       f"{len(unlocked)}: {_sample(unlocked)}")
    installed = obs.plugins
    if obs.plugins_doc.ok:
        not_installed = sorted(desired.plugins.names - installed)
        not_desired = sorted(installed - desired.plugins.names)
        if not_installed:
            report.add(ATTENTION, section, "plugins desired, not installed", f"{len(not_installed)}: {_sample(not_installed)}")
        if not_desired:
            report.add(ATTENTION, section, "plugins installed, not desired", f"{len(not_desired)}: {_sample(not_desired)}")
    if desired.doc.ok:
        _plugin_states(report, desired.plugins, obs.settings)
    markets = obs.marketplaces
    if obs.marketplaces_doc.ok:
        gap = sorted(desired.marketplaces - markets)
        more = sorted(markets - desired.marketplaces)
        if gap:
            report.add(ATTENTION, section, "marketplaces desired, not known", f"{len(gap)}: {_sample(gap)}")
        if more:
            report.add(ATTENTION, section, "marketplaces known, not desired", f"{len(more)}: {_sample(more)}")


def _skill_revisions(report: StatusReport, pins: dict[str, object], lock: SkillLock) -> None:
    """Desired pin vs the lock's recorded folder hash. Lock-level only: files are never hashed."""
    section, observed = THIRD_PARTY_SECTION, lock.skills
    compared = sorted(n for n in pins if n in observed)
    if not compared:
        return
    if lock.version != KNOWN_LOCK_VERSION:
        report.add(ATTENTION, section, "skill hashes not compared",
                   f"lock version {lock.version!r} not verified (known: {KNOWN_LOCK_VERSION}); "
                   f"{len(compared)} revision(s) unverified")
        return
    # "same" and "different" only happen between hashes of one kind, so name that kind.
    groups: dict[tuple[str, str], list[str]] = {}
    for name in compared:
        result = compare_folder_hashes(pins[name], observed[name].get("skillFolderHash"))
        kind = folder_hash_kind(pins[name]) if result in ("same", "different") else ""
        groups.setdefault((result, kind), []).append(name)
    messages = {
        "same": (INFO, "skills at the pinned revision",
                 "same recorded upstream folder hash; installed files not verified"),
        "different": (ATTENTION, "skills at a different revision",
                      "recorded upstream folder hash differs from the pin (lock-level)"),
        "not-comparable": (ATTENTION, "skill hashes not comparable (unverified)",
                           "pin and lock hash use different or unrecognized formats"),
        "not-recorded": (ATTENTION, "skills without a recorded hash", "lock entry has no usable folder hash"),
        "no-pin": (INFO, "skills without a pin", "desired state records no folder hash"),
    }
    for result, (severity, subject, why) in messages.items():
        for (found, kind), names in sorted(groups.items()):
            if found == result:
                label = f"{HASH_KIND_LABELS[kind]}; " if kind else ""
                report.add(severity, section, subject, f"{len(names)} ({label}{why}): {_sample(names)}")


def _plugin_states(report: StatusReport, wanted: PluginValues, live: SettingsView) -> None:
    """Explicit true/false on both sides, never defaulted. Only user-scope settings are read."""
    section = THIRD_PARTY_SECTION
    if live.plugins_status in ("unknown", "invalid"):
        if live.plugins_status == "unknown":
            why = live.error or live.doc_status
        else:
            why = "'enabledPlugins' is not an object"
        report.add(ATTENTION, section, "plugin enabled state", f"unknown: live settings {why}")
        return
    desired, actual = wanted.explicit, live.plugins.explicit
    invalid = sorted(set(wanted.invalid) | set(live.plugins.invalid))
    differs = sorted(n for n in desired if n in actual and desired[n] != actual[n])
    unspecified = sorted(n for n in desired if n not in actual and n not in invalid)
    # Names, not explicit values: a live-only entry with a bad value is still not desired.
    undesired = sorted(live.plugins.names - wanted.names)
    findings = (
        (differs, "plugin enabled state differs", ""),
        (invalid, "plugin enabled values not true/false", " (not compared)"),
        (unspecified, "plugins unspecified in live settings",
         " (the default for a missing entry was not verified; only user settings are read)"),
        (undesired, "plugins set in live settings, not desired", ""),
    )
    for items, subject, why in findings:
        if items:
            report.add(ATTENTION, section, subject, f"{len(items)}{why}: {_sample(items)}")


@dataclass(frozen=True)
class AgentModel:
    """An agent file's `model:` line: set (with its value), absent, or not checkable."""
    state: Literal["set", "absent", "unreadable"]
    value: str | None = None


def _agent_model(path: Path) -> AgentModel:
    """The `model:` line from the YAML front matter; body text never counts.

    Front matter sits at the top, so only a bounded prefix is read.
    """
    try:
        raw = fs.read_prefix(path, AGENT_READ_LIMIT)
    except OSError:
        return AgentModel("unreadable")
    text = raw[:AGENT_READ_LIMIT].decode("utf-8-sig", errors="replace")
    front = _FRONT_MATTER_RE.match(text.replace("\r\n", "\n"))
    if front is None and len(raw) > AGENT_READ_LIMIT:
        return AgentModel("unreadable")
    match = _MODEL_RE.search(front.group(1)) if front else None
    return AgentModel("set", match.group(1)) if match else AgentModel("absent")


def _models(report: StatusReport, obs: Observed) -> None:
    p = report.paths
    section = "Model configuration"
    repo_doc = read_json_object(p.repo / "config" / "settings.json")
    repo_model = repo_doc.data.get("model") if repo_doc.ok else None
    live = obs.settings
    if live.doc_status == "ok" and repo_model and live.model and live.model != repo_model:
        report.add(ATTENTION, section, "default model",
                   f"repo reference {repo_model}, live settings {live.model} (not changed by this tool)")
    elif live.doc_status == "ok" and repo_model and live.model == repo_model:
        report.add(INFO, section, "default model", f"{repo_model} in both repo reference and live settings")
    for name in repo_agents(p.repo):
        target = p.claude_agents / name
        if fs.inspect_path(target).kind != "file":
            continue
        repo_agent, live_agent = _agent_model(p.repo / "agents" / name), _agent_model(target)
        if "unreadable" in (repo_agent.state, live_agent.state):
            report.add(ATTENTION, section, name, "model line not checked (unreadable or too large)")
        elif live_agent.state == "absent" and repo_agent.state == "set":
            report.add(ATTENTION, section, name, f"installed copy has no model line (inherits the session "
                       f"model); repo pins {repo_agent.value}")
        elif live_agent.value != repo_agent.value:
            report.add(ATTENTION, section, name, f"installed {live_agent.value}, repo {repo_agent.value}")


def _registries(report: StatusReport, obs: Observed) -> None:
    p = report.paths
    section = "Native registries and settings"
    docs = [("skills CLI lock", obs.lock.doc), ("plugin registry", obs.plugins_doc),
            ("marketplace registry", obs.marketplaces_doc)]
    for label, doc in docs:
        if doc.ok:
            report.add(INFO, section, label, f"readable ({doc.path})")
        elif doc.status == "missing":
            report.add(INFO, section, label, f"not present ({doc.path})")
        else:
            report.add(ATTENTION, section, label, f"{doc.status}: {doc.error} ({doc.path})")
    live = obs.settings
    if live.doc_status != "ok" and (live.doc_status != "missing" or live.error):
        report.add(ATTENTION, section, "live settings", f"{live.doc_status}: {live.error}")
    problem = state_dir_problem(p)
    if problem:
        report.add(ATTENTION, section, "state directory", problem)
    message = relative_claude_dir_message(p)
    if message:
        report.add(ATTENTION, section, CLAUDE_DIR_ENV, message)


def _lifecycle(report: StatusReport, view: ownership.StateView) -> None:
    p = report.paths
    section = LIFECYCLE_SECTION
    for problem in view.problems:
        report.add(ATTENTION, section, "state", f"{problem} (installs are blocked until resolved)")
    doc = view.doc
    if doc is None:
        return
    if os.path.realpath(view.state_dir) != os.path.realpath(p.state):
        report.add(INFO, section, "state directory", f"receipts read from the bound state directory {view.state_dir}")
    pending = doc.pending
    if pending is not None:
        report.add(ATTENTION, section, "pending transaction",
                   f"{pending['operation']} ({pending['action']} {pending['kind']} {pending['id']}, phase "
                   f"{pending['phase']}); run `manage.py recover` (preview first)")
    repo = ({component_key("skill", n) for n in repo_skills(p.repo)}
            | {component_key("agent", n) for n in repo_agents(p.repo)})
    for key in sorted(k for k in doc.receipts if k not in repo):
        # The installed object is still checked: a copy does not need its source.
        _check_managed(report, section, f"{key} (no longer in repo)", doc.receipts[key])
    if doc.receipts:
        report.add(INFO, section, "receipts", f"{len(doc.receipts)} managed component(s)")


def build_status(paths: Paths) -> StatusReport:
    report = StatusReport(paths)
    obs = read_observed(paths)
    view = ownership.load_view(paths)
    _first_party(report, obs.lock.names, view.doc.receipts if view.doc else {})
    _lifecycle(report, view)
    _third_party(report, obs)
    _models(report, obs)
    _registries(report, obs)
    return report


SECTION_ORDER = ("First-party skills", "First-party agents", "Name collisions", "Installed entries",
                 "Other installed skills (not in this repo)", "Other installed agents (not in this repo)",
                 THIRD_PARTY_SECTION, "Model configuration", LIFECYCLE_SECTION, "Native registries and settings")


def render(report: StatusReport) -> str:
    p = report.paths
    state = "present" if fs.inspect_path(p.state).kind != "missing" else "absent"
    lines = ["personal-ai-settings status (read-only; nothing was changed)",
             f"  repo     {p.repo}", f"  claude   {p.claude}", f"  native   {p.agents}",
             f"  state    {p.state} ({state})"]
    sections: dict[str, list[Finding]] = {}
    for finding in report.findings:
        sections.setdefault(finding.section, []).append(finding)
    ordered = sorted(sections.items(), key=lambda kv: SECTION_ORDER.index(kv[0])
                     if kv[0] in SECTION_ORDER else len(SECTION_ORDER))
    for section, findings in ordered:
        lines += ["", section]
        width = min(max(len(f.subject) for f in findings), 34)
        for f in findings:
            mark = "!" if f.severity == ATTENTION else " "
            lines.append(f"  {mark} {f.subject:<{width}}  {f.message}")
    lines += ["", f"{report.attention} item(s) need attention (marked !). Ownership is never inferred: "
              "only a lifecycle receipt makes a component managed."]
    return "\n".join(lines)
