"""Read-only validation orchestrator.

Runs each first-party skill's own validator and freshness script and aggregates the
outcomes. It holds no domain rules: those stay in the skills (ADR 0002). It only runs
scripts at fixed, conventional paths inside `skills/<name>/` of the repository it is
given; installed components are never scanned or executed.

Conventions (a skill may omit either script; the omission is reported, never passed):
    scripts/validate_skill.py        exit 0 valid · 1 invalid · other = error
    hooks/reference-freshness.py     ADR 0005 contract: exit 0 ok · 1 errors (or stale with
                                     --strict) · 2 usage/runtime; accepts --strict, --as-of

Skipped and unavailable checks make a run incomplete. That still exits 0 unless the caller
asks for completeness (`require_complete`, CLI `--require-validators`), so a script can opt in
to treating an incomplete run as a failure.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from . import standalone

PASSED, WARNING, FAILED, SKIPPED, UNAVAILABLE = "passed", "warning", "failed", "skipped", "unavailable"
LABELS = {PASSED: "PASS", WARNING: "WARN", FAILED: "FAIL", SKIPPED: "SKIP", UNAVAILABLE: "UNAVAILABLE"}

VALIDATOR = "scripts/validate_skill.py"
FRESHNESS = "hooks/reference-freshness.py"
DEFAULT_TIMEOUT = 60.0
OUTPUT_LINES = 12


@dataclass(frozen=True)
class Options:
    """How a run behaves: one value, so the settings travel together instead of as loose flags."""
    strict: bool = False
    standalone: bool = False
    as_of: str | None = None
    timeout: float = DEFAULT_TIMEOUT
    require_complete: bool = False


@dataclass(frozen=True)
class Check:
    skill: str
    kind: str
    status: str
    detail: str = ""
    output: tuple[str, ...] = ()
    code: int | None = None  # the script's exit code, when it ran to completion


@dataclass
class Report:
    checks: list[Check] = field(default_factory=list)
    require_complete: bool = False  # an incomplete run then counts as failed

    def count(self, status: str) -> int:
        return sum(c.status == status for c in self.checks)

    @property
    def incomplete(self) -> bool:
        return self.count(UNAVAILABLE) + self.count(SKIPPED) > 0

    @property
    def failed(self) -> bool:
        return self.count(FAILED) > 0 or (self.require_complete and self.incomplete)


def discover_skills(repo: Path) -> list[str]:
    skills = repo / "skills"
    if not skills.is_dir():
        return []
    return sorted(p.name for p in skills.iterdir() if p.is_dir() and not p.name.startswith("."))


def _escapes_skills_dir(skill: Path) -> bool:
    """True when the skill directory resolves outside its repository's skills/ (a symlink)."""
    try:
        skill.resolve().relative_to(skill.parent.resolve())
    except ValueError:
        return True
    return False


def _trusted_script(skill: Path, rel: str) -> tuple[Path | None, str]:
    """The script at its conventional path, or None with the reason it will not run."""
    if _escapes_skills_dir(skill):
        return None, "skill directory resolves outside skills/; not executed"
    path = skill / rel
    if not os.path.lexists(path):
        return None, f"no {rel}"
    if not path.is_file():
        return None, f"{rel} is not a regular file"
    try:
        path.resolve().relative_to(skill.resolve())
    except ValueError:
        return None, f"{rel} resolves outside the skill; not executed"
    return path, ""


def _run(script: Path, cwd: Path, timeout: float, args: tuple[str, ...] = ()) -> tuple[int | None, tuple[str, ...], str]:
    """(exit code or None, output tail, problem). Explicit argument list, no shell."""
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    try:
        done = subprocess.run([sys.executable, str(script), *args], cwd=cwd, env=env, capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=timeout,
                              stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return None, (), f"timed out after {timeout:g}s"
    except OSError as exc:
        return None, (), f"could not start: {exc}"
    lines = [ln for ln in (done.stdout + done.stderr).splitlines() if ln.strip()]
    return done.returncode, tuple(lines[-OUTPUT_LINES:]), ""


def _exit_detail(code: int) -> str:
    return "usage or runtime error (exit 2)" if code == 2 else f"exit {code}"


def _execute(skill: str, kind: str, script: Path, cwd: Path, timeout: float, args: tuple[str, ...] = (),
             *, passed: str, failure: str = "{}") -> Check:
    """Run one script: exit 0 passes; any other exit or a problem fails.

    `failure` formats the exit description, so a caller can add context around it."""
    code, output, problem = _run(script, cwd, timeout, args)
    if problem:
        return Check(skill, kind, FAILED, problem)
    if code == 0:
        return Check(skill, kind, PASSED, passed, code=0)
    return Check(skill, kind, FAILED, failure.format(_exit_detail(code)), output, code)


def _validator_check(skill: Path, options: Options) -> Check:
    script, why = _trusted_script(skill, VALIDATOR)
    if script is None:
        return Check(skill.name, "validator", UNAVAILABLE, why)
    return _execute(skill.name, "validator", script, skill, options.timeout, passed=VALIDATOR)


def _freshness_check(skill: Path, options: Options) -> Check:
    script, why = _trusted_script(skill, FRESHNESS)
    if script is None:
        return Check(skill.name, "freshness", UNAVAILABLE, why)
    base = ("--as-of", options.as_of) if options.as_of else ()

    def run(args: tuple[str, ...]) -> Check:
        return _execute(skill.name, "freshness", script, skill, options.timeout, args, passed=FRESHNESS)

    if options.strict:
        return run((*base, "--strict"))
    default = run(base)
    if default.status != PASSED:
        return default
    # Default mode cannot tell "fresh" from "stale but only a warning" by exit code, so
    # ask the script again in strict mode. Contract-only; no output parsing.
    strict_run = run((*base, "--strict"))
    if strict_run.code == 1:
        return Check(skill.name, "freshness", WARNING, "stale references (--strict would fail)", default.output)
    return strict_run


def _standalone_findings(skill: Path, repo: Path) -> list[Check]:
    findings = standalone.check_skill(skill, repo)
    if not findings:
        return [Check(skill.name, "standalone", PASSED, "self-contained")]
    return [Check(skill.name, "standalone", WARNING, f"known exception: {f.detail} ({f.known})") if f.known
            else Check(skill.name, "standalone", FAILED, f.detail) for f in findings]


def _standalone_validator(skill: Path, validator: Check, options: Options) -> Check:
    """Re-run the skill's validator on a lone copy, so a hidden dependency on the repository shows."""
    kind = "standalone-validator"
    if validator.status == UNAVAILABLE:
        return Check(skill.name, kind, SKIPPED, "no validator to run")
    if validator.status != PASSED:
        return Check(skill.name, kind, SKIPPED, "validator does not pass in the repository")
    try:
        with tempfile.TemporaryDirectory(prefix="aisettings-standalone ") as tmp:
            copy = Path(tmp) / skill.name
            shutil.copytree(skill, copy, symlinks=True)
            return _execute(skill.name, kind, copy / VALIDATOR, copy, options.timeout,
                            passed="validator passes on a lone copy",
                            failure="validator depends on the repository: {} on a lone copy")
    except OSError as exc:
        return Check(skill.name, kind, FAILED, f"could not copy the skill: {exc}")


def _standalone_checks(skill: Path, repo: Path, validator: Check, options: Options) -> list[Check]:
    if _escapes_skills_dir(skill):
        # Not scanned or copied: its content is not part of this repository.
        return [Check(skill.name, "standalone", FAILED, "skill directory is a symlink resolving outside skills/")]
    return [*_standalone_findings(skill, repo), _standalone_validator(skill, validator, options)]


def run_validation(repo: Path, names: list[str], options: Options = Options()) -> Report:
    report = Report(require_complete=options.require_complete)
    for name in names:
        skill = repo / "skills" / name
        validator = _validator_check(skill, options)
        report.checks.append(validator)
        report.checks.append(_freshness_check(skill, options))
        if options.standalone:
            report.checks.extend(_standalone_checks(skill, repo, validator, options))
    return report


def render(report: Report) -> str:
    lines = []
    for check in report.checks:
        lines.append(f"{LABELS[check.status]:<11} {check.skill}  {check.kind}  {check.detail}".rstrip())
        lines.extend(f"            | {line}" for line in check.output)
    counts = ", ".join(f"{report.count(s)} {s}" for s in (PASSED, WARNING, FAILED, SKIPPED, UNAVAILABLE))
    lines.append("")
    lines.append(f"Summary: {counts}")
    if report.incomplete:
        lines.append("Validation is incomplete: some checks did not run (skipped or unavailable). "
                     "That is not a pass." + (" Failed: --require-validators." if report.require_complete else ""))
    if report.failed:
        lines.append("Result: FAILED")
    return "\n".join(lines)
