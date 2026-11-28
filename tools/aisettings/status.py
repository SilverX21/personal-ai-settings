"""`status`: compare repository components with what is installed. Read-only.

Ownership is never inferred. Without ownership records (planned, not built) every
first-party install is "ownership unknown", whatever its name, content or link target.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from . import fsinspect as fs
from .config import Paths, state_dir_problem
from .registries import (JsonDoc, SettingsView, SkillLock, read_desired_third_party,
                         read_installed_plugins, read_json_object, read_known_marketplaces,
                         read_settings_view, read_skill_lock)

ATTENTION, INFO = "attention", "info"
SAMPLE = 5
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


def _check_install(report: StatusReport, section: str, item: Install, native_names: set[str]) -> None:
    name, source, target, expect_dir = item.name, item.source, item.target, item.is_dir
    info = fs.inspect_path(target)
    ownership = "ownership unknown"
    if info.kind == "missing":
        report.add(INFO, section, name, "not installed")
    elif info.kind == "symlink":
        if not info.target_exists:
            report.add(ATTENTION, section, name, f"dangling symlink -> {info.link_target}")
        elif fs.same_location(target, source):
            report.add(INFO, section, name, f"symlink to this repo; content follows the repo ({ownership})")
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
            report.add(INFO, section, name, f"{kind}, content identical to repo ({ownership})")
        elif cmp.verdict == "line-endings-only":
            report.add(INFO, section, name, f"{kind}, identical except line endings ({ownership})")
        elif cmp.verdict == "incomplete":
            report.add(ATTENTION, section, name, f"{kind}, comparison incomplete (unreadable, special or vanished entry, or too large)")
        else:
            detail = _describe_comparison(cmp) if expect_dir else "content differs"
            report.add(ATTENTION, section, name,
                       f"{kind}, divergent copy — not necessarily unauthorized ({ownership}): {detail}")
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


def _first_party(report: StatusReport, native_names: set[str]) -> None:
    p = report.paths
    skills = repo_skills(p.repo)
    for name in skills:
        _check_install(report, "First-party skills",
                       Install(name, p.repo / "skills" / name, p.claude_skills / name, True), native_names)
        if fs.inspect_path(p.native_skills / name).kind != "missing":
            report.add(ATTENTION, "Name collisions", name, f"same name exists in {p.native_skills}")
        if fs.inspect_path(p.repo / "skills" / name / ".claude-plugin" / "plugin.json").kind == "file":
            report.add(INFO, "First-party skills", name, f"has a plugin manifest; loads as {name}@skills-dir")
    agents = repo_agents(p.repo)
    for name in agents:
        _check_install(report, "First-party agents",
                       Install(name, p.repo / "agents" / name, p.claude_agents / name, False), set())
    installed_skills, err = fs.list_dir(p.claude_skills)
    if err:
        report.add(ATTENTION, "Installed entries", str(p.claude_skills), err)
    installed_agents, err = fs.list_dir(p.claude_agents)
    if err:
        report.add(ATTENTION, "Installed entries", str(p.claude_agents), err)
    _check_case_collisions(report, skills, installed_skills, str(p.claude_skills))
    _check_case_collisions(report, agents, installed_agents, str(p.claude_agents))
    _other_entries(report, installed_skills, installed_agents, set(skills), set(agents), native_names)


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
    section = "Third-party (desired vs observed)"
    desired = read_desired_third_party(p.repo / "third-party" / "manifest.json")
    if not desired.doc.ok:
        report.add(ATTENTION, section, "third-party/manifest.json", f"desired state {desired.doc.status}"
                   + (f": {desired.doc.error}" if desired.doc.error else ""))
    observed = lock.skills
    if lock.doc.ok:
        missing = sorted(set(desired.skills) - set(observed))
        extra = sorted(set(observed) - set(desired.skills))
        differs = sorted(n for n, pin in desired.skills.items()
                         if n in observed and pin and observed[n].get("skillFolderHash") != pin)
        if missing:
            report.add(ATTENTION, section, "skills desired, not observed", f"{len(missing)}: {_sample(missing)}")
        if differs:
            report.add(ATTENTION, section, "skills at a different revision",
                       f"{len(differs)} (desired pin != observed hash): {_sample(differs)}")
        if extra:
            report.add(ATTENTION, section, "skills observed, not desired", f"{len(extra)}: {_sample(extra)}")
        folders, _ = fs.list_dir(p.native_skills)
        without_files = sorted(n for n in observed if n not in folders)
        unlocked = sorted(n for n in folders if n not in observed and not n.startswith("."))
        if without_files:
            report.add(ATTENTION, section, "lock entries without a folder", f"{len(without_files)}: {_sample(without_files)}")
        if unlocked:
            report.add(INFO, section, "native folders without a lock entry (ownership unknown)",
                       f"{len(unlocked)}: {_sample(unlocked)}")
    installed = obs.plugins
    if obs.plugins_doc.ok:
        not_installed = sorted(set(desired.plugins) - installed)
        not_desired = sorted(installed - set(desired.plugins))
        if not_installed:
            report.add(ATTENTION, section, "plugins desired, not installed", f"{len(not_installed)}: {_sample(not_installed)}")
        if not_desired:
            report.add(ATTENTION, section, "plugins installed, not desired", f"{len(not_desired)}: {_sample(not_desired)}")
    settings = obs.settings
    if settings.doc_status == "ok" and desired.doc.ok:
        changed = sorted(n for n in set(desired.plugins) | set(settings.enabled_plugins)
                         if desired.plugins.get(n, False) != settings.enabled_plugins.get(n, False))
        if changed:
            report.add(ATTENTION, section, "plugin enabled state differs", f"{len(changed)}: {_sample(changed)}")
    markets = obs.marketplaces
    if obs.marketplaces_doc.ok:
        gap = sorted(desired.marketplaces - markets)
        more = sorted(markets - desired.marketplaces)
        if gap:
            report.add(ATTENTION, section, "marketplaces desired, not known", f"{len(gap)}: {_sample(gap)}")
        if more:
            report.add(ATTENTION, section, "marketplaces known, not desired", f"{len(more)}: {_sample(more)}")


AGENT_READ_LIMIT = 1024 * 1024


def _agent_model(path: Path) -> tuple[bool, str | None]:
    """(readable, `model:` value) from the YAML front matter; body text never counts.

    Front matter sits at the top, so only a bounded prefix is read.
    """
    try:
        raw = fs.read_prefix(path, AGENT_READ_LIMIT)
    except OSError:
        return False, None
    text = raw[:AGENT_READ_LIMIT].decode("utf-8-sig", errors="replace")
    front = _FRONT_MATTER_RE.match(text.replace("\r\n", "\n"))
    if front is None and len(raw) > AGENT_READ_LIMIT:
        return False, None
    match = _MODEL_RE.search(front.group(1)) if front else None
    return True, match.group(1) if match else None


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
        (repo_ok, repo_value), (live_ok, live_value) = _agent_model(p.repo / "agents" / name), _agent_model(target)
        if not (repo_ok and live_ok):
            report.add(ATTENTION, section, name, "model line not checked (unreadable or too large)")
        elif live_value is None and repo_value:
            report.add(ATTENTION, section, name, f"installed copy has no model line (inherits the session "
                       f"model); repo pins {repo_value}")
        elif live_value != repo_value:
            report.add(ATTENTION, section, name, f"installed {live_value}, repo {repo_value}")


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
    if live.doc_status not in ("ok", "missing"):
        report.add(ATTENTION, section, "live settings", f"{live.doc_status}: {live.error}")
    problem = state_dir_problem(p)
    if problem:
        report.add(ATTENTION, section, "state directory", problem)


def build_status(paths: Paths) -> StatusReport:
    report = StatusReport(paths)
    obs = read_observed(paths)
    _first_party(report, set(obs.lock.skills))
    _third_party(report, obs)
    _models(report, obs)
    _registries(report, obs)
    return report


SECTION_ORDER = ("First-party skills", "First-party agents", "Name collisions", "Installed entries",
                 "Other installed skills (not in this repo)", "Other installed agents (not in this repo)",
                 "Third-party (desired vs observed)", "Model configuration", "Native registries and settings")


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
    lines += ["", f"{report.attention} item(s) need attention (marked !). Ownership is never inferred."]
    return "\n".join(lines)
