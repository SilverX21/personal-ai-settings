#!/usr/bin/env python3
"""Repository management entry point: read-only `status`, `doctor` and `validate`; `install`,
`recover` and `rebind`, which preview by default and change nothing without --apply.

    python3 tools/manage.py status [--repo DIR] [--claude-dir DIR] [--agents-dir DIR] [--state-dir DIR]
    python3 tools/manage.py doctor [same options]
    python3 tools/manage.py validate [SKILL] [--repo DIR] [--strict] [--standalone] [--require-validators] [--as-of DATE] [--timeout SECONDS]
    python3 tools/manage.py install {skill,agent} NAME --mode {copy,symlink} [--apply] [same options as status]
    python3 tools/manage.py recover [--apply] [same options as status]
    python3 tools/manage.py rebind [--apply] [same options as status]

Exit codes:
    status    0 nothing needs attention · 1 at least one item needs attention · 2 usage error
    doctor    0 all required prerequisites present · 1 a required prerequisite is missing · 2 usage error
    validate  0 no failed check (by default warnings, skipped and unavailable checks do not
              fail) · 1 at least one failed check, or any skipped or unavailable check with
              --require-validators · 2 usage error
    install   0 installed, already installed (no-op) or preview ready · 1 blocked or refused,
              including a pending transaction · 2 usage error
    recover   0 nothing pending, finished or rolled back (or preview of either) · 1 blocked:
              everything preserved, pending record kept · 2 usage error
    rebind    0 rebound, not bound yet, already bound, or preview ready · 1 blocked · 2 usage error

    If the account home is unknown (no usable password-database entry), the coordination
    directory cannot be located: status and doctor still report, and every write is blocked (1).
"""

import sys

# Read-only commands must not leave bytecode caches next to the tooling. Set before
# the first local import.
sys.dont_write_bytecode = True

# aisettings/__init__.py holds only the constant, so importing it is safe on any
# Python 3. The version check runs before anything that needs a newer interpreter,
# so an old Python gets a clear message instead of a syntax error.
from aisettings import MIN_PYTHON  # noqa: E402

if sys.version_info < MIN_PYTHON:
    sys.stderr.write("tools/manage.py needs Python %d.%d or newer (found %d.%d).\n"
                     % (*MIN_PYTHON, *sys.version_info[:2]))
    sys.exit(2)

import argparse  # noqa: E402
import re  # noqa: E402
from datetime import date  # noqa: E402
from pathlib import Path  # noqa: E402

from aisettings import doctor, lifecycle, status, validate  # noqa: E402
from aisettings.config import default_repo, resolve_paths  # noqa: E402


def _shorten_home(text: str) -> str:
    """Show the home directory as ~ so output stays readable and safe to share."""
    home = str(Path.home())
    if len(home) <= 1:
        return text
    # Whole path component only: home /Users/a must not turn /Users/ab into ~b, and a
    # path that merely contains /Users/a further in is someone else's directory.
    pattern = r"(?<![^\s(\[\"'=,:])" + re.escape(home) + r"(?=[/\\\s)\]\"',;:]|$)"
    return re.sub(pattern, "~", text)


def _iso_date(text: str) -> str:
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        try:
            date.fromisoformat(text)
            return text
        except ValueError:
            pass
    raise argparse.ArgumentTypeError(f"not a valid YYYY-MM-DD date: {text!r}")


def _positive_seconds(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number: {text!r}") from None
    if not value > 0 or value == float("inf"):
        raise argparse.ArgumentTypeError("must be a positive number")
    return value


def _run_validate(args) -> int:
    repo = Path(args.repo).absolute() if args.repo else default_repo()
    names = validate.discover_skills(repo)
    if not names:
        sys.stderr.write(f"no skills found under {repo / 'skills'}\n")
        return 2
    if args.skill is not None:
        if args.skill not in names:
            sys.stderr.write(f"unknown skill {args.skill!r}; choose one of: {', '.join(names)}\n")
            return 2
        names = [args.skill]
    options = validate.Options(strict=args.strict, standalone=args.standalone, as_of=args.as_of,
                               timeout=args.timeout, require_complete=args.require_validators)
    report = validate.run_validation(repo, names, options)
    print(_shorten_home(validate.render(report)))
    return 1 if report.failed else 0


def _not_a_repo(paths) -> bool:
    if (paths.repo / "skills").is_dir():
        return False
    sys.stderr.write(f"not a repository root (no skills/): {paths.repo}\n")
    return True


def _run_install(args, paths) -> int:
    if _not_a_repo(paths):
        return 2
    try:
        component = lifecycle.discover(paths, args.kind, args.name)
    except ValueError as exc:
        sys.stderr.write(f"{_shorten_home(str(exc))}\n")
        return 2
    if args.apply:
        outcome = lifecycle.apply_install(paths, component, args.mode)
    else:
        outcome = lifecycle.preview_install(paths, component, args.mode)
    print(_shorten_home(outcome.text()))
    return outcome.code


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="manage.py", description="Repository management commands.")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--repo", help="repository root (default: this checkout)")
    common.add_argument("--claude-dir", help="Claude configuration directory (default: $CLAUDE_CONFIG_DIR or ~/.claude)")
    common.add_argument("--agents-dir", help="native third-party skills directory (default: ~/.agents)")
    common.add_argument("--state-dir", help="management state directory (default: platform state dir; "
                        "$PERSONAL_AI_SETTINGS_STATE_DIR overrides)")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status", parents=[common], help="compare repo components with installed state")
    sub.add_parser("doctor", parents=[common], help="check prerequisites and capabilities")
    install = sub.add_parser("install", parents=[common],
                             help="install one first-party skill or agent into a vacant slot (preview by default)")
    install.add_argument("kind", choices=("skill", "agent"))
    install.add_argument("name", help="skill directory name, or agent file name (for example helper.md)")
    install.add_argument("--mode", required=True, choices=("copy", "symlink"),
                         help="copy (independent of this checkout) or symlink (follows this checkout)")
    install.add_argument("--apply", action="store_true", help="make the change (default: preview only)")
    recover = sub.add_parser("recover", parents=[common],
                             help="finish or roll back an interrupted install (preview by default)")
    recover.add_argument("--apply", action="store_true", help="make the change (default: preview only)")
    rebind = sub.add_parser("rebind", parents=[common],
                            help="move the profile's binding to --state-dir/--agents-dir (preview by default)")
    rebind.add_argument("--apply", action="store_true", help="make the change (default: preview only)")
    check = sub.add_parser("validate", help="run each skill's own validators (read-only)")
    check.add_argument("skill", nargs="?", help="validate only this skill (default: all)")
    check.add_argument("--repo", help="repository root (default: this checkout)")
    check.add_argument("--strict", action="store_true", help="stale references fail instead of warn")
    check.add_argument("--standalone", action="store_true",
                       help="also check each skill as a lone copy (links, symlinks, paths, validator)")
    check.add_argument("--require-validators", action="store_true",
                       help="fail when any check is skipped or unavailable (default: reported, exit 0)")
    check.add_argument("--as-of", type=_iso_date, help="evaluate freshness as of YYYY-MM-DD (default: today)")
    check.add_argument("--timeout", type=_positive_seconds, default=validate.DEFAULT_TIMEOUT,
                       help="seconds allowed per script (default: %(default)g)")
    return parser


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")  # Windows consoles may not encode every path
        except (AttributeError, ValueError):
            pass
    args = build_parser().parse_args(argv)
    if args.command == "validate":
        return _run_validate(args)
    paths = resolve_paths(args.repo, args.claude_dir, args.agents_dir, args.state_dir)
    if args.command == "install":
        return _run_install(args, paths)
    if args.command in ("recover", "rebind"):
        outcome = (lifecycle.recover if args.command == "recover" else lifecycle.rebind)(paths, args.apply)
        print(_shorten_home(outcome.text()))
        return outcome.code
    if args.command == "status":
        if _not_a_repo(paths):
            return 2
        report = status.build_status(paths)
        print(_shorten_home(status.render(report)))
        return 1 if report.attention else 0
    report = doctor.run_doctor(paths)
    print(_shorten_home(doctor.render(report)))
    return 1 if report.required_failures else 0


if __name__ == "__main__":
    sys.exit(main())
