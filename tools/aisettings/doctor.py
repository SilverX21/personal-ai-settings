"""`doctor`: read-only environment diagnostics.

Tools are located on PATH, never executed, except `git` (version and read-only
queries). Symlink support is never probed by creating a link: it is reported as
likely, unlikely or unknown from read-only signals.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from . import MIN_PYTHON
from . import fsinspect as fs
from .config import CLAUDE_DIR_ENV, Paths, coordination_dir_problem, relative_claude_dir_message, state_dir_problem
from .registries import JsonDoc, read_installed_plugins, read_skill_lock

REQUIRED, COMPONENT, OPTIONAL, CAPABILITY, LOCATION = (
    "Required", "Component-specific", "Optional integrations", "Capabilities", "Locations")
OK, MISSING, WARN, UNKNOWN, INFO = "ok", "missing", "warn", "unknown", "info"

SHELL_SCRIPT_GLOBS = ("install.sh", "use.sh", ".githooks/pre-commit", "skills/*/scripts/*.sh")


@dataclass
class Check:
    category: str
    name: str
    status: str
    detail: str


@dataclass
class DoctorReport:
    checks: list[Check] = field(default_factory=list)

    def add(self, category: str, name: str, status: str, detail: str) -> None:
        self.checks.append(Check(category, name, status, detail))

    @property
    def required_failures(self) -> int:
        return sum(c.category == REQUIRED and c.status == MISSING for c in self.checks)


def _run_git(args: list[str], repo: Path, git: str) -> tuple[int, bytes]:
    # Read-only queries only. Disable optional index locks/refreshes and the fsmonitor
    # hook, which a repository's config could otherwise point at an arbitrary program.
    env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0"}
    try:
        proc = subprocess.run([git, "-c", "core.fsmonitor=false", "-C", str(repo), *args],
                              capture_output=True, timeout=15, env=env)
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, str(exc).encode()
    return proc.returncode, proc.stdout


def _registry_level(doc: JsonDoc) -> str:
    """A missing registry is normal before first use; any other failure deserves a warning."""
    if doc.ok:
        return OK
    return INFO if doc.status == "missing" else WARN


def _windows_symlink_signal() -> tuple[str, str]:
    """Developer Mode or elevation usually allow symlink creation. Both are read-only checks."""
    dev_mode = admin = None
    try:
        import winreg  # type: ignore[import-not-found]
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"SOFTWARE\Microsoft\Windows\CurrentVersion\AppModelUnlock") as key:
            dev_mode = bool(winreg.QueryValueEx(key, "AllowDevelopmentWithoutDevLicense")[0])
    except (ImportError, OSError):
        pass
    try:
        import ctypes
        admin = bool(ctypes.windll.shell32.IsUserAnAdmin())  # type: ignore[attr-defined]
    except (AttributeError, OSError):
        pass
    if dev_mode or admin:
        return "likely", f"Developer Mode={dev_mode}, elevated={admin}; not probed"
    if dev_mode is False and admin is False:
        return "unlikely", "Developer Mode off and not elevated; use copy mode when it exists"
    return "unknown", "could not read Developer Mode or elevation; needs an isolated test"


def run_doctor(paths: Paths, *, which=shutil.which, platform: str | None = None,
               version_info=None, windows_symlink_signal=_windows_symlink_signal) -> DoctorReport:
    platform = sys.platform if platform is None else platform
    version_info = sys.version_info if version_info is None else version_info
    windows = platform == "win32"
    report = DoctorReport()

    version = ".".join(map(str, version_info[:3]))
    if tuple(version_info[:2]) >= MIN_PYTHON:
        report.add(REQUIRED, "python", OK, f"{version} ({sys.executable})")
    else:
        report.add(REQUIRED, "python", MISSING, f"{version}; need {'.'.join(map(str, MIN_PYTHON))}+")
    repo_ok = fs.inspect_path(paths.repo / "skills").kind == "dir"
    report.add(REQUIRED, "repository", OK if repo_ok else MISSING,
               str(paths.repo) if repo_ok else f"{paths.repo} has no skills/ directory")
    git = which("git")
    if git:
        code, out = _run_git(["--version"], paths.repo, git)
        report.add(REQUIRED, "git", OK, out.decode(errors="replace").strip() if code == 0 else git)
    else:
        report.add(REQUIRED, "git", MISSING, "not on PATH")
    problem = state_dir_problem(paths)
    report.add(REQUIRED, "state directory location", MISSING if problem else OK,
               problem or f"{paths.state} (outside provider directories)")
    # Only lifecycle writes need it, so an unknown location warns instead of failing doctor.
    problem = coordination_dir_problem(paths)
    report.add(REQUIRED, "coordination directory", WARN if problem else OK,
               f"{problem}; lifecycle writes are blocked" if problem else str(paths.coordination))

    # Component-specific prerequisites: missing ones affect only that component.
    bash = which("bash")
    if windows:
        report.add(COMPONENT, "legacy install.sh / use.sh", UNKNOWN,
                   "POSIX-only (Bash + symlinks); not supported on Windows")
        if bash and "system32" in bash.lower():
            report.add(COMPONENT, "bash (dotnet-master hooks)", WARN,
                       f"{bash} is the WSL launcher, not Git Bash; Claude Code needs Git for Windows for Bash hooks")
        else:
            report.add(COMPONENT, "bash (dotnet-master hooks)", OK if bash else MISSING,
                       bash or "Git Bash not found; hooks would run under PowerShell and fail (non-blocking)")
    else:
        report.add(COMPONENT, "bash (install.sh, dotnet-master hooks)", OK if bash else MISSING, bash or "not on PATH")
    jq = which("jq")
    report.add(COMPONENT, "jq (dotnet-master hooks)", OK if jq else WARN,
               jq or "missing: the hooks exit successfully without it, so guard rules are silently inactive")
    py3 = which("python3")
    report.add(COMPONENT, "python3 on PATH (skill validators)", OK if py3 else WARN,
               py3 or "skill scripts are documented as `python3 …`; use the available launcher instead")

    # Optional integrations: never executed.
    for tool, why in (("claude", "Claude Code CLI"), ("npx", "native skills CLI (npx skills) and cspell"),
                      ("cspell", "pre-commit spellcheck (falls back to npx)"), ("graphify", "knowledge graph")):
        found = which(tool)
        report.add(OPTIONAL, tool, OK if found else INFO, f"{found} — {why}" if found else f"not found — {why}")

    message = relative_claude_dir_message(paths)
    if message:
        report.add(LOCATION, CLAUDE_DIR_ENV, WARN, message)
    for label, path in (("Claude config", paths.claude), ("Claude skills", paths.claude_skills),
                        ("Claude agents", paths.claude_agents), ("native skills", paths.native_skills),
                        ("state directory", paths.state)):
        info = fs.inspect_path(path)
        if info.kind == "missing":
            note = "not created yet (read-only commands never create it)" if path == paths.state else "absent"
            report.add(LOCATION, label, INFO, f"{path} — {note}")
        elif info.kind in ("dir", "symlink") and (info.kind == "dir" or info.target_exists):
            writable = os.access(path, os.W_OK)
            report.add(LOCATION, label, OK, f"{path} ({'writable' if writable else 'not writable'}"
                       f"{'; via symlink' if info.kind == 'symlink' else ''}{'; access check approximate on Windows' if windows else ''})")
        else:
            report.add(LOCATION, label, WARN, f"{path} is {info.kind}" + (f": {info.error}" if info.error else ""))
    for label, doc in (("native skills lock", read_skill_lock(paths.native_lock).doc),
                       ("plugin registry", read_installed_plugins(paths.plugins_registry)[0])):
        report.add(LOCATION, label, _registry_level(doc), f"{doc.status} ({doc.path})")

    if windows:
        verdict, detail = windows_symlink_signal()
        report.add(CAPABILITY, "symlink creation", WARN if verdict == "unlikely" else UNKNOWN, f"{verdict}: {detail}")
    else:
        report.add(CAPABILITY, "symlink creation", INFO, "expected on POSIX; not probed (read-only)")
    report.add(CAPABILITY, "directory junctions", INFO, "creation deferred (docs/adr/0003); existing ones are detected")
    if git:
        _check_repo_symlinks(report, paths.repo, git)
    _check_line_endings(report, paths.repo)
    _check_case_sensitivity(report, paths.repo)
    return report


def _check_repo_symlinks(report: DoctorReport, repo: Path, git: str) -> None:
    code, out = _run_git(["ls-files", "-s", "-z"], repo, git)
    if code != 0:
        report.add(CAPABILITY, "repo symlinks checkout", UNKNOWN, "not a git checkout or git failed")
        return
    tracked = [rec.split(b"\t", 1)[1].decode("utf-8", "replace")
               for rec in out.split(b"\0") if rec.startswith(b"120000 ") and b"\t" in rec]
    plain = [t for t in tracked if fs.inspect_path(repo / t).kind != "symlink"]
    if plain:
        report.add(CAPABILITY, "repo symlinks checkout", WARN,
                   f"{len(plain)}/{len(tracked)} tracked symlinks are not symlinks on disk "
                   f"(core.symlinks off?) — presets and templates are broken in this checkout")
    else:
        report.add(CAPABILITY, "repo symlinks checkout", OK, f"{len(tracked)} tracked symlinks present as symlinks")


def _check_line_endings(report: DoctorReport, repo: Path) -> None:
    crlf = []
    for pattern in SHELL_SCRIPT_GLOBS:
        for path in sorted(repo.glob(pattern)):
            if fs.inspect_path(path).kind != "file":
                continue
            try:
                if b"\r\n" in fs.read_prefix(path, 1 << 20):
                    crlf.append(path.relative_to(repo).as_posix())
            except OSError:
                continue
    if crlf:
        report.add(CAPABILITY, "shell script line endings", WARN, f"CRLF breaks Bash scripts: {', '.join(crlf)}")
    else:
        report.add(CAPABILITY, "shell script line endings", OK, "LF")


def _check_case_sensitivity(report: DoctorReport, repo: Path) -> None:
    probe = repo / "AGENTS.md"
    if fs.inspect_path(probe).kind == "missing":
        probe = repo / "skills"
    swapped = probe.with_name(probe.name.swapcase())
    if fs.inspect_path(probe).kind == "missing":
        report.add(CAPABILITY, "filesystem case sensitivity", UNKNOWN, "no probe file")
    elif fs.inspect_path(swapped).kind == "missing":
        report.add(CAPABILITY, "filesystem case sensitivity", INFO, "case-sensitive (repo filesystem)")
    else:
        report.add(CAPABILITY, "filesystem case sensitivity", INFO,
                   "case-insensitive (repo filesystem): names differing only by case collide")


def render(report: DoctorReport) -> str:
    lines = ["personal-ai-settings doctor (read-only; nothing was installed or changed)"]
    marks = {OK: "ok", MISSING: "MISSING", WARN: "warn", UNKNOWN: "unknown", INFO: "-"}
    for category in (REQUIRED, COMPONENT, OPTIONAL, LOCATION, CAPABILITY):
        checks = [c for c in report.checks if c.category == category]
        if not checks:
            continue
        lines += ["", category]
        width = max(len(c.name) for c in checks)
        for c in checks:
            lines.append(f"  {marks[c.status]:<8} {c.name:<{width}}  {c.detail}")
    failures = report.required_failures
    lines += ["", "All required prerequisites present." if not failures
              else f"{failures} required prerequisite(s) missing."]
    return "\n".join(lines)
