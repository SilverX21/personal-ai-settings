#!/usr/bin/env python3
"""Repository management entry point. Phase 1: read-only `status` and `doctor`.

    python3 tools/manage.py status [--repo DIR] [--claude-dir DIR] [--agents-dir DIR] [--state-dir DIR]
    python3 tools/manage.py doctor [same options]

Exit codes:
    status  0 nothing needs attention · 1 at least one item needs attention · 2 usage error
    doctor  0 all required prerequisites present · 1 a required prerequisite is missing · 2 usage error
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
from pathlib import Path  # noqa: E402

from aisettings import doctor, status  # noqa: E402
from aisettings.config import resolve_paths  # noqa: E402


def _shorten_home(text: str) -> str:
    """Show the home directory as ~ so output stays readable and safe to share."""
    home = str(Path.home())
    if len(home) <= 1:
        return text
    # Whole path component only: home /Users/a must not turn /Users/ab into ~b, and a
    # path that merely contains /Users/a further in is someone else's directory.
    pattern = r"(?<![^\s(\[\"'=,:])" + re.escape(home) + r"(?=[/\\\s)\]\"',;:]|$)"
    return re.sub(pattern, "~", text)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="manage.py", description="Read-only management commands.")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--repo", help="repository root (default: this checkout)")
    common.add_argument("--claude-dir", help="Claude configuration directory (default: $CLAUDE_CONFIG_DIR or ~/.claude)")
    common.add_argument("--agents-dir", help="native third-party skills directory (default: ~/.agents)")
    common.add_argument("--state-dir", help="management state directory (default: platform state dir; "
                        "$PERSONAL_AI_SETTINGS_STATE_DIR overrides)")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status", parents=[common], help="compare repo components with installed state")
    sub.add_parser("doctor", parents=[common], help="check prerequisites and capabilities")
    return parser


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")  # Windows consoles may not encode every path
        except (AttributeError, ValueError):
            pass
    args = build_parser().parse_args(argv)
    paths = resolve_paths(args.repo, args.claude_dir, args.agents_dir, args.state_dir)
    if args.command == "status":
        if not (paths.repo / "skills").is_dir():
            sys.stderr.write(f"not a repository root (no skills/): {paths.repo}\n")
            return 2
        report = status.build_status(paths)
        print(_shorten_home(status.render(report)))
        return 1 if report.attention else 0
    report = doctor.run_doctor(paths)
    print(_shorten_home(doctor.render(report)))
    return 1 if report.required_failures else 0


if __name__ == "__main__":
    sys.exit(main())
