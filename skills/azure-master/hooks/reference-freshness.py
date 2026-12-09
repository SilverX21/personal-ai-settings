#!/usr/bin/env python3
"""Check that azure-master references carry a recent `last_reviewed` date.

Exit codes: 0 no errors (stale references only warn) · 1 metadata errors, or stale
references with --strict · 2 invalid arguments or runtime errors.

Scope: every Markdown file under references/ except README.md index files.
The script only reads; it never rewrites a review date.
"""

from __future__ import annotations

import argparse
import re
import sys
from datetime import date
from pathlib import Path

# Any `last_reviewed:` line counts as metadata; its value must then be a valid date.
LINE_RE = re.compile(r"^last_reviewed:[ \t]*(.*?)[ \t]*$", re.MULTILINE)
VALUE_RE = re.compile(r"""^(["']?)(\d{4}-\d{2}-\d{2})\1$""")
DEFAULT_THRESHOLD_DAYS = 45


def outside_fences(text: str) -> str:
    """Drop fenced code blocks: a `last_reviewed:` example there is not metadata."""
    kept, fenced = [], False
    for line in text.split("\n"):
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
            continue
        if not fenced:
            kept.append(line)
    return "\n".join(kept)


def iso_date(text: str) -> date:
    # fullmatch first: date.fromisoformat also accepts forms such as 20260911.
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        try:
            return date.fromisoformat(text)
        except ValueError:
            pass
    raise argparse.ArgumentTypeError(f"not a valid YYYY-MM-DD date: {text!r}")


def non_negative(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not an integer: {text!r}") from None
    if value < 0:
        raise argparse.ArgumentTypeError("must be >= 0")
    return value


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--threshold-days", "--max-age-days", dest="threshold_days", type=non_negative,
                        default=DEFAULT_THRESHOLD_DAYS,
                        help="days after which a reference is stale (default: 45; --max-age-days is the legacy name)")
    parser.add_argument("--as-of", type=iso_date, default=None,
                        help="evaluate as of this YYYY-MM-DD date (default: today)")
    parser.add_argument("--strict", action="store_true", help="stale references fail the check")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1],
                        help="skill root directory (default: the skill this script lives in)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    as_of = args.as_of or date.today()
    refs_dir = args.root / "references"
    if not refs_dir.is_dir():
        print(f"ERROR: references directory not found: {refs_dir}", file=sys.stderr)
        return 2
    paths = [p for p in sorted(refs_dir.rglob("*.md")) if p.name != "README.md"]
    if not paths:
        print(f"ERROR: no reference files under {refs_dir}", file=sys.stderr)
        return 2

    errors: list[str] = []
    stale: list[str] = []
    for path in paths:
        rel = path.relative_to(args.root).as_posix()
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            print(f"ERROR: cannot read {rel}: {exc}", file=sys.stderr)
            return 2
        line = LINE_RE.search(outside_fences(text))
        if not line:
            errors.append(f"{rel}: missing last_reviewed metadata")
            continue
        value = VALUE_RE.match(line.group(1))
        try:
            reviewed = date.fromisoformat(value.group(2)) if value else None
        except ValueError:
            reviewed = None
        if reviewed is None:
            errors.append(f"{rel}: invalid last_reviewed value {line.group(1)!r} (use YYYY-MM-DD)")
            continue
        age = (as_of - reviewed).days
        if age < 0:
            errors.append(f"{rel}: last_reviewed {reviewed} is in the future (as of {as_of})")
        elif age > args.threshold_days:
            stale.append(f"{rel}: stale, {age} days old (reviewed {reviewed}, threshold {args.threshold_days})")

    for item in errors:
        print(f"ERROR: {item}")
    for item in stale:
        print(f"{'ERROR' if args.strict else 'WARNING'}: {item}")
    failed = bool(errors) or (args.strict and bool(stale))
    if stale and not args.strict:
        print("Stale references are warnings; review them against official Microsoft documentation, then update "
              "last_reviewed. Use --strict to fail on them.")
    verdict = "FAILED" if failed else "OK"
    print(f"Reference freshness {verdict}: {len(paths)} files checked as of {as_of}; "
          f"{len(errors)} errors, {len(stale)} stale.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
