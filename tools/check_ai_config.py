#!/usr/bin/env python3
"""Read-only AI configuration drift and health checker.

Detects without modifying any live settings or printing config contents/secrets:
  1. Missing trusted project paths in ~/.codex/config.toml
  2. Instruction kernel drift across global tool files vs repo AGENTS.md
  3. Duplicate skill installations and broken skill symlinks
  4. Skill version/hash mismatches vs repo and unpinned/mismatched MCP package versions

Exit codes: 0 = clean, 1 = findings detected, 2 = error (unreadable/invalid input).
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import tomllib

ALL_CHECKS = ("trusted-paths", "kernel-drift", "skills", "versions")
UNPINNED_TAGS = frozenset({"latest", "next", "canary"})
PKG_SPEC_RE = re.compile(r"^((?:@[A-Za-z0-9._-]+/)?[A-Za-z0-9._-]+)@([A-Za-z0-9._-]+)$")
FRONTMATTER_RE = re.compile(r"\A---\r?\n(.*?)\r?\n---(?:\r?\n|\Z)", re.S)
VERSION_LINE_RE = re.compile(r"^[ \t]*version:[ \t]*['\"]?([^'\"\r\n#]+?)['\"]?[ \t]*(?:#.*)?$", re.M)


@dataclass
class CheckReport:
    findings: list[dict[str, str]] = field(default_factory=list)
    errors: list[dict[str, str]] = field(default_factory=list)
    notes: list[dict[str, str]] = field(default_factory=list)

    def add_finding(self, check: str, message: str) -> None:
        self.findings.append({"check": check, "message": message})

    def add_error(self, check: str, message: str) -> None:
        self.errors.append({"check": check, "message": message})

    def add_note(self, check: str, message: str) -> None:
        self.notes.append({"check": check, "message": message})

    @property
    def exit_code(self) -> int:
        if self.errors:
            return 2
        if self.findings:
            return 1
        return 0


def sha256_prefix(data: bytes, length: int = 16) -> str:
    return sha256(data).hexdigest()[:length]


def parse_skill_version(text: str) -> str | None:
    match = FRONTMATTER_RE.match(text)
    if not match:
        return None
    ver_match = VERSION_LINE_RE.search(match.group(1))
    if not ver_match:
        return None
    return ver_match.group(1).strip()


def load_toml(path: Path, check: str, report: CheckReport) -> dict | None:
    if not path.exists() and not path.is_symlink():
        return None
    try:
        with path.open("rb") as fh:
            data = tomllib.load(fh)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        report.add_error(check, f"failed to read TOML {path}: {type(exc).__name__}")
        return None
    if not isinstance(data, dict):
        report.add_error(check, f"invalid TOML root object in {path}")
        return None
    return data


def load_json(path: Path, check: str, report: CheckReport) -> dict | None:
    if not path.exists() and not path.is_symlink():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        report.add_error(check, f"failed to read JSON {path}: {type(exc).__name__}")
        return None
    if not isinstance(data, dict):
        report.add_error(check, f"invalid JSON root object in {path}")
        return None
    return data


def check_trusted_paths(home: Path, report: CheckReport) -> None:
    config_path = home / ".codex" / "config.toml"
    data = load_toml(config_path, "trusted-paths", report)
    if data is None:
        if not report.errors:
            report.add_note("trusted-paths", f"absent: {config_path}")
        return
    projects = data.get("projects")
    if projects is None:
        report.add_note("trusted-paths", "0 trusted project entries in ~/.codex/config.toml")
        return
    if not isinstance(projects, dict):
        report.add_error("trusted-paths", "invalid [projects] table in ~/.codex/config.toml")
        return
    missing = 0
    for project_path in sorted(projects.keys()):
        try:
            Path(project_path).stat()
        except FileNotFoundError:
            missing += 1
            report.add_finding("trusted-paths", f"missing trusted path in ~/.codex/config.toml: {project_path}")
        except OSError as exc:
            report.add_error("trusted-paths", f"cannot stat trusted path {project_path}: {type(exc).__name__}")
    report.add_note("trusted-paths", f"checked {len(projects)} trusted paths ({missing} missing)")


def check_kernel_drift(home: Path, repo: Path, report: CheckReport) -> None:
    canonical_path = repo / "AGENTS.md"
    try:
        canonical = canonical_path.read_bytes()
    except OSError as exc:
        report.add_error("kernel-drift", f"cannot read canonical {canonical_path}: {type(exc).__name__}")
        return
    if not canonical.strip():
        report.add_error("kernel-drift", f"canonical kernel is empty: {canonical_path}")
        return

    canon_trimmed = canonical.rstrip(b"\r\n")
    canon_hash = sha256_prefix(canonical)
    surfaces = [
        ("claude", home / ".claude" / "CLAUDE.md"),
        ("codex", home / ".codex" / "AGENTS.md"),
        ("antigravity", home / ".gemini" / "config" / "AGENTS.md"),
        ("home", home / "AGENTS.md"),
        ("opencode", home / ".config" / "opencode" / "AGENTS.md"),
    ]
    for label, path in surfaces:
        try:
            content = path.read_bytes()
        except FileNotFoundError:
            report.add_finding("kernel-drift", f"missing {label} instruction file: {path}")
            continue
        except OSError as exc:
            report.add_error("kernel-drift", f"unreadable {label} instruction file {path}: {type(exc).__name__}")
            continue
        if content == canonical:
            report.add_note("kernel-drift", f"{label}: exact match ({len(content)} B, sha256:{canon_hash})")
        elif content.startswith(canon_trimmed) and (
            len(content) == len(canon_trimmed) or content[len(canon_trimmed):len(canon_trimmed) + 1] in (b"\n", b"\r")
        ):
            suffix_bytes = len(content) - len(canon_trimmed)
            report.add_note(
                "kernel-drift",
                f"{label}: kernel prefix ok + {suffix_bytes} B suffix (sha256:{sha256_prefix(content)})",
            )
        else:
            report.add_finding(
                "kernel-drift",
                f"{label} drifted from repo AGENTS.md: {path} (sha256:{sha256_prefix(content)} vs repo sha256:{canon_hash})",
            )


@dataclass
class SkillEntry:
    name: str
    root_label: str
    path: Path
    resolved: Path
    skill_md_hash: str
    version: str | None


def iter_skill_dirs(home: Path, repo: Path, report: CheckReport) -> list[SkillEntry]:
    roots: list[tuple[str, Path]] = [
        ("repo", repo / "skills"),
        ("claude", home / ".claude" / "skills"),
        ("agents", home / ".agents" / "skills"),
        ("codex", home / ".codex" / "skills"),
    ]

    # Include synced skill containers when present (omit account/org UUIDs from labels).
    for label, synced_base in (
        ("claude-synced", home / ".claude" / "skills" / "synced"),
        ("agents-synced", home / ".agents" / "skills" / "synced"),
    ):
        if synced_base.is_dir():
            for child in sorted(synced_base.iterdir()):
                if child.is_dir() and not child.name.startswith("."):
                    roots.append((label, child))

    plugin_synced = home / ".claude" / "plugins" / "synced"
    if plugin_synced.is_dir():
        for org_dir in sorted(plugin_synced.iterdir()):
            if not org_dir.is_dir() or org_dir.name.startswith("."):
                continue
            for plugin_dir in sorted(org_dir.iterdir()):
                skills_sub = plugin_dir / "skills"
                if skills_sub.is_dir() and not plugin_dir.name.startswith("."):
                    roots.append((f"claude-plugin-synced:{plugin_dir.name}", skills_sub))

    entries: list[SkillEntry] = []
    for root_label, root_dir in roots:
        if not root_dir.exists():
            continue
        try:
            children = sorted(root_dir.iterdir())
        except OSError as exc:
            report.add_error("skills", f"cannot list {root_dir}: {type(exc).__name__}")
            continue
        for child in children:
            if child.name.startswith(".") or child.name == "synced":
                continue
            if child.is_symlink() and not child.exists():
                report.add_finding("skills", f"broken symlink in {root_label}: {child.name}")
                continue
            if not child.is_dir():
                continue
            skill_md = child / "SKILL.md"
            if not skill_md.is_file():
                continue
            try:
                raw = skill_md.read_bytes()
                text = raw.decode("utf-8", errors="replace")
                resolved = child.resolve(strict=True)
            except OSError as exc:
                report.add_error("skills", f"cannot read {skill_md}: {type(exc).__name__}")
                continue
            entries.append(
                SkillEntry(
                    name=child.name,
                    root_label=root_label,
                    path=child,
                    resolved=resolved,
                    skill_md_hash=sha256_prefix(raw),
                    version=parse_skill_version(text),
                )
            )
    return entries


def check_skills(entries: list[SkillEntry], report: CheckReport) -> None:
    by_name: dict[str, list[SkillEntry]] = {}
    for entry in entries:
        by_name.setdefault(entry.name, []).append(entry)

    duplicates = 0
    for name in sorted(by_name):
        group = by_name[name]
        # Symlinks resolving to the same physical directory are one installation, not duplicates.
        distinct_by_resolved: dict[Path, list[str]] = {}
        for item in group:
            distinct_by_resolved.setdefault(item.resolved, []).append(item.root_label)
        if len(distinct_by_resolved) > 1:
            duplicates += 1
            locations = ", ".join(
                "/".join(labels) for labels in distinct_by_resolved.values()
            )
            report.add_finding(
                "skills",
                f"duplicate skill '{name}' across {len(distinct_by_resolved)} distinct trees: {locations}",
            )
    report.add_note("skills", f"scanned {len(entries)} skill entries across {len(by_name)} unique names ({duplicates} duplicated)")


def extract_mcp_packages(servers: object, tool_label: str) -> list[tuple[str, str, str, str]]:
    """Return [(tool, server_name, package, version)] using strict package-spec matching only."""
    found: list[tuple[str, str, str, str]] = []
    if not isinstance(servers, dict):
        return found
    for server_name, cfg in sorted(servers.items()):
        if not isinstance(cfg, dict):
            continue
        args = cfg.get("args")
        if not isinstance(args, list):
            continue
        for arg in args:
            if not isinstance(arg, str):
                continue
            match = PKG_SPEC_RE.match(arg.strip())
            if match:
                pkg, ver = match.group(1), match.group(2)
                found.append((tool_label, str(server_name), pkg, ver))
    return found


def check_versions(home: Path, entries: list[SkillEntry], report: CheckReport) -> None:
    repo_skills = {e.name: e for e in entries if e.root_label == "repo"}
    skill_mismatches = 0
    for entry in sorted(entries, key=lambda e: (e.name, e.root_label)):
        if entry.root_label == "repo":
            continue
        repo_entry = repo_skills.get(entry.name)
        if repo_entry is None or entry.resolved == repo_entry.resolved:
            continue
        if entry.version != repo_entry.version:
            skill_mismatches += 1
            report.add_finding(
                "versions",
                f"skill '{entry.name}' version differs in {entry.root_label}: "
                f"{entry.version or 'unversioned'} vs repo {repo_entry.version or 'unversioned'}",
            )
        elif entry.skill_md_hash != repo_entry.skill_md_hash:
            skill_mismatches += 1
            report.add_finding(
                "versions",
                f"skill '{entry.name}' SKILL.md hash differs in {entry.root_label} "
                f"(both {entry.version or 'unversioned'}, sha256:{entry.skill_md_hash} vs repo sha256:{repo_entry.skill_md_hash})",
            )

    mcp_records: list[tuple[str, str, str, str]] = []
    codex_cfg = load_toml(home / ".codex" / "config.toml", "versions", report)
    if codex_cfg is not None:
        mcp_records.extend(extract_mcp_packages(codex_cfg.get("mcp_servers"), "codex"))
    for label, rel in (("claude", ".claude.json"), ("claude-settings", ".claude/settings.json")):
        claude_cfg = load_json(home / rel, "versions", report)
        if claude_cfg is not None:
            mcp_records.extend(extract_mcp_packages(claude_cfg.get("mcpServers"), label))

    by_pkg: dict[str, list[tuple[str, str, str]]] = {}
    for tool, server, pkg, ver in mcp_records:
        if ver.lower() in UNPINNED_TAGS:
            report.add_finding("versions", f"unpinned MCP package in {tool} server '{server}': {pkg}@{ver}")
        by_pkg.setdefault(pkg, []).append((tool, server, ver))

    for pkg in sorted(by_pkg):
        versions = {ver for _, _, ver in by_pkg[pkg]}
        if len(versions) > 1:
            summary = ", ".join(f"{tool}:{server}={ver}" for tool, server, ver in by_pkg[pkg])
            report.add_finding("versions", f"MCP package version mismatch for '{pkg}': {summary}")

    report.add_note(
        "versions",
        f"checked {len(repo_skills)} repo skills ({skill_mismatches} mismatches) and {len(mcp_records)} MCP package specs",
    )


def run_checks(home: Path, repo: Path, selected: list[str]) -> CheckReport:
    report = CheckReport()
    want = set(ALL_CHECKS) if "all" in selected else set(selected)
    if "trusted-paths" in want:
        check_trusted_paths(home, report)
    if "kernel-drift" in want:
        check_kernel_drift(home, repo, report)
    entries: list[SkillEntry] = []
    if "skills" in want or "versions" in want:
        entries = iter_skill_dirs(home, repo, report)
    if "skills" in want:
        check_skills(entries, report)
    if "versions" in want:
        check_versions(home, entries, report)
    return report


def format_text(report: CheckReport) -> str:
    lines: list[str] = []
    for item in report.errors:
        lines.append(f"ERROR    [{item['check']}] {item['message']}")
    for item in report.findings:
        lines.append(f"FINDING  [{item['check']}] {item['message']}")
    for item in report.notes:
        lines.append(f"OK       [{item['check']}] {item['message']}")
    lines.append(
        f"Summary: {len(report.findings)} finding(s), {len(report.errors)} error(s)"
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    default_repo = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--home", type=Path, default=Path.home(), help="home directory to inspect (read-only)")
    parser.add_argument("--repo", type=Path, default=default_repo, help="personal-ai-settings repo root")
    parser.add_argument(
        "--check",
        action="append",
        choices=("all", *ALL_CHECKS),
        help="check(s) to run (default: all)",
    )
    parser.add_argument("--json", action="store_true", help="output JSON report")
    args = parser.parse_args(argv)

    selected = args.check or ["all"]
    report = run_checks(args.home, args.repo, selected)
    if args.json:
        print(
            json.dumps(
                {
                    "exit_code": report.exit_code,
                    "findings": report.findings,
                    "errors": report.errors,
                    "notes": report.notes,
                },
                indent=2,
            )
        )
    else:
        print(format_text(report))
    return report.exit_code


if __name__ == "__main__":
    sys.exit(main())
