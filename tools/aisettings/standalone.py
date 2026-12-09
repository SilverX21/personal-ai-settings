"""Static checks for one skill treated as a lone, copied directory (ADR 0002).

Read-only. Reports what would break if the skill were installed without the rest of
this repository. It does not impose one structure on every skill: only the minimum a
skill needs (`SKILL.md` with a matching name and a description) plus references that
must resolve inside the skill.
"""

from __future__ import annotations

import ast
import os
import re
import sys
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from urllib.parse import unquote

TEXT_SUFFIXES = {".md", ".json", ".py", ".sh", ".yaml", ".yml", ".txt"}
SKIP_DIRS = {".git", "node_modules", "__pycache__"}

LINK_RE = re.compile(r"\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+[\"'][^)]*[\"'])?\s*\)")
SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
# Captures the whole path token, so each distinct path is its own finding.
MACHINE_PATH_RE = re.compile(r"""(?:/Users/|/home/)[A-Za-z0-9._-]+/[^\s`'"()<>\[\]]*|[A-Za-z]:\\Users\\[^\s`'"()<>\[\]]*""")
REQUIREMENTS_HEADING_RE = re.compile(r"^#{1,6}\s+Requirements\s*$", re.IGNORECASE)
BACKTICK_RE = re.compile(r"`([^`\s]+)`")

class Kind(StrEnum):
    """Finding categories. An enum so a mistyped kind fails at import, not silently."""
    MISSING_FILE = "missing-file"                # SKILL.md absent or unreadable
    SKILL_MD = "skill-md"                        # SKILL.md frontmatter: missing, wrong name, no description
    SYMLINK = "symlink"
    BROKEN_LINK = "broken-link"
    EXTERNAL_REFERENCE = "external-reference"
    MACHINE_PATH = "machine-path"
    ROOT_AGENT = "root-agent"
    UNDECLARED_DEPENDENCY = "undeclared-dependency"  # non-stdlib Python import not in ## Requirements


# Architectural exceptions the owner knows about (roadmap; ADR 0002). Keyed by
# (skill, kind, subject) so a *new* problem in the same skill is still a failure.
KNOWN_EXCEPTIONS = {
    ("plan-master", Kind.ROOT_AGENT, "plan-explorer"): "uses root agents/ (roadmap Phase 7)",
    ("plan-master", Kind.ROOT_AGENT, "plan-code"): "uses root agents/ (roadmap Phase 7)",
    ("plan-master", Kind.ROOT_AGENT, "plan-tests"): "uses root agents/ (roadmap Phase 7)",
    ("plan-master", Kind.ROOT_AGENT, "plan-docs"): "uses root agents/ (roadmap Phase 7)",
    ("travel-partner", Kind.MACHINE_PATH, "SKILL.md -> /Users/nunoaraujo/iCliGo/CLAUDE.md"):
        "intentional machine-specific dependency",
    ("travel-partner", Kind.MACHINE_PATH, "SKILL.md -> /Users/nunoaraujo/iCliGo/"):
        "intentional machine-specific dependency (the same directory)",
    ("dotnet-master", Kind.EXTERNAL_REFERENCE, "README.md -> ../../claude/model-policy.md"):
        "documentation link outside the skill (roadmap Phase 6)",
}


@dataclass(frozen=True)
class Finding:
    kind: Kind
    subject: str    # stable key for known exceptions
    detail: str     # what the owner reads
    known: str | None = None  # reason when it is a recorded exception


def _frontmatter(text: str) -> dict[str, str] | None:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    values: dict[str, str] = {}
    for line in lines[1:]:
        if line.strip() == "---":
            return values
        key, sep, value = line.partition(":")
        if sep and not line.startswith((" ", "\t")):
            values[key.strip()] = value.strip()
    return None


def _walk(skill: Path):
    """os.walk for the checks: one place decides what is never scanned, so no check can disagree."""
    for dirpath, dirnames, filenames in os.walk(skill, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        yield Path(dirpath), dirnames, sorted(filenames)


def _text_files(skill: Path):
    for dirpath, _dirs, filenames in _walk(skill):
        for name in filenames:
            path = dirpath / name
            if path.suffix.lower() in TEXT_SUFFIXES and not path.is_symlink():
                try:
                    yield path, path.read_text(encoding="utf-8")
                except (OSError, UnicodeDecodeError):
                    continue


def _outside_fences(text: str):
    """Yield (line_number, line) for lines not inside fenced code blocks."""
    fenced = False
    for number, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
            continue
        if not fenced:
            yield number, line


def _is_inside(path: str, root: str) -> bool:
    return path == root or path.startswith(root + os.sep)


def _check_skill_md(skill: Path) -> list[Finding]:
    skill_md = skill / "SKILL.md"
    if not skill_md.is_file():
        return [Finding(Kind.MISSING_FILE, "SKILL.md", "missing SKILL.md")]
    try:
        front = _frontmatter(skill_md.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        return [Finding(Kind.MISSING_FILE, "SKILL.md", f"SKILL.md unreadable: {exc}")]
    if front is None:
        return [Finding(Kind.SKILL_MD, "SKILL.md", "SKILL.md has no YAML frontmatter")]
    findings = []
    if front.get("name") != skill.name:
        findings.append(Finding(Kind.SKILL_MD, "SKILL.md name",
                                f"SKILL.md name {front.get('name')!r} does not match directory {skill.name!r}"))
    if not front.get("description"):
        findings.append(Finding(Kind.SKILL_MD, "SKILL.md description", "SKILL.md has no description"))
    return findings


def _check_symlinks(skill: Path) -> list[Finding]:
    findings = []
    root = os.path.realpath(skill)
    for dirpath, dirnames, filenames in _walk(skill):
        for name in (*dirnames, *filenames):  # both already sorted
            path = dirpath / name
            if not path.is_symlink():
                continue
            rel = path.relative_to(skill).as_posix()
            target = os.path.realpath(path)
            if not os.path.lexists(target):
                findings.append(Finding(Kind.SYMLINK, rel, f"{rel}: dangling symlink -> {os.readlink(path)}"))
            elif not _is_inside(target, root):
                findings.append(Finding(Kind.SYMLINK, rel, f"{rel}: symlink escapes the skill -> {os.readlink(path)}"))
    return findings


def _check_links(skill: Path) -> list[Finding]:
    findings = []
    root = os.path.normpath(skill)
    for path, text in _text_files(skill):
        if path.suffix.lower() != ".md":
            continue
        rel = path.relative_to(skill).as_posix()
        for number, line in _outside_fences(text):
            for raw in LINK_RE.findall(line):
                target = unquote(raw.split("#", 1)[0].split("?", 1)[0])
                if not target or SCHEME_RE.match(target):
                    continue
                subject = f"{rel} -> {raw.split('#', 1)[0]}"
                if target.startswith("/"):
                    findings.append(Finding(Kind.EXTERNAL_REFERENCE, subject,
                                            f"{rel}:{number}: absolute link {raw}"))
                    continue
                resolved = os.path.normpath(os.path.join(path.parent, target))
                if not _is_inside(resolved, root):
                    findings.append(Finding(Kind.EXTERNAL_REFERENCE, subject,
                                            f"{rel}:{number}: link leaves the skill: {raw}"))
                elif not os.path.exists(resolved):
                    findings.append(Finding(Kind.BROKEN_LINK, subject, f"{rel}:{number}: broken link {raw}"))
    return findings


def _check_machine_paths(skill: Path) -> list[Finding]:
    findings = []
    for path, text in _text_files(skill):
        rel = path.relative_to(skill).as_posix()
        seen: set[str] = set()
        for number, line in enumerate(text.splitlines(), 1):
            for match in MACHINE_PATH_RE.finditer(line):
                token = match.group(0).rstrip(".,;:")
                if token not in seen:  # a repeated path is one finding; a different path is another
                    seen.add(token)
                    findings.append(Finding(Kind.MACHINE_PATH, f"{rel} -> {token}",
                                            f"{rel}:{number}: machine-specific path {token}"))
    return findings


def _check_root_agents(skill: Path, repo: Path) -> list[Finding]:
    root_agents = {p.stem for p in (repo / "agents").glob("*.md")} if (repo / "agents").is_dir() else set()
    bundled = {p.stem for p in (skill / "agents").glob("*.md")} if (skill / "agents").is_dir() else set()
    needed = root_agents - bundled
    if not needed:
        return []
    # Whole names only: `helper` must not match `helper-agent`, `my-helper` or `helpers`.
    names = "|".join(re.escape(n) for n in sorted(needed, key=len, reverse=True))
    pattern = re.compile(rf"(?<![\w-])({names})(?![\w-])")
    findings = []
    seen: set[str] = set()
    for path, text in _text_files(skill):
        if path.suffix.lower() != ".md":
            continue
        for match in pattern.finditer(text):
            name = match.group(1)
            if name not in seen:
                seen.add(name)
                rel = path.relative_to(skill).as_posix()
                findings.append(Finding(Kind.ROOT_AGENT, name,
                                        f"{rel}: uses `{name}`, defined in the repository's agents/ and not bundled"))
    return findings


def _declared_requirements(skill: Path) -> set[str]:
    """Backticked names in SKILL.md's `## Requirements` section, up to the next heading."""
    try:
        text = (skill / "SKILL.md").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return set()
    declared: set[str] = set()
    inside = False
    for _number, line in _outside_fences(text):
        if line.startswith("#"):
            inside = bool(REQUIREMENTS_HEADING_RE.match(line))
        elif inside:
            declared.update(BACKTICK_RE.findall(line))
    return declared


def _check_python_imports(skill: Path) -> list[Finding]:
    # Only Python: imports are exact to parse. Shell commands are not checked (owner decision).
    declared = _declared_requirements(skill)
    bundled: set[str] = set()
    for _dirpath, dirnames, filenames in _walk(skill):
        bundled.update(dirnames)
        bundled.update(Path(n).stem for n in filenames if n.endswith(".py"))
    findings = []
    seen: set[str] = set()
    for path, text in _text_files(skill):
        if path.suffix.lower() != ".py":
            continue
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError):  # ValueError: null bytes before Python 3.12
            continue  # the skill's own validator or tests report broken code
        rel = path.relative_to(skill).as_posix()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
            else:
                continue
            for top in (name.split(".")[0] for name in names):
                if (top in seen or top in sys.stdlib_module_names or top in bundled
                        or top in declared):
                    continue
                seen.add(top)
                findings.append(Finding(Kind.UNDECLARED_DEPENDENCY, top,
                                        f"{rel}:{node.lineno}: imports `{top}`, not in the standard "
                                        "library and not listed under ## Requirements in SKILL.md"))
    return findings


def check_skill(skill: Path, repo: Path) -> list[Finding]:
    """All standalone findings for one skill, known exceptions marked."""
    findings = (_check_skill_md(skill) + _check_symlinks(skill) + _check_links(skill)
                + _check_machine_paths(skill) + _check_root_agents(skill, repo)
                + _check_python_imports(skill))
    return [Finding(f.kind, f.subject, f.detail, KNOWN_EXCEPTIONS.get((skill.name, f.kind, f.subject)))
            for f in findings]
