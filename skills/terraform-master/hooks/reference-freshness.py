#!/usr/bin/env python3
"""Report freshness of terraform-master reference markdown files.

Exit codes: 0 no errors (stale references only warn) · 1 missing, invalid or future
metadata, or stale references with --strict · 2 invalid arguments or runtime errors.

Scope: every Markdown file under references/, README.md index files included.
The script only reads; it never rewrites a review date.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

# Any `last_reviewed:` line counts as metadata; its value must then be a valid date.
LINE_RE = re.compile(r"(?m)^last_reviewed:[ \t]*(.*?)[ \t]*$")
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


@dataclass(frozen=True)
class Result:
    path: Path
    status: str
    reviewed: date | None
    age_days: int | None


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
    parser.add_argument(
        "--threshold-days", "--max-age-days", dest="threshold_days", type=non_negative,
        default=DEFAULT_THRESHOLD_DAYS,
        help="Age in days after which a reference is stale (default: 45; --max-age-days is an alias).",
    )
    parser.add_argument("--as-of", type=iso_date, default=None,
                        help="Evaluate as of this YYYY-MM-DD date (default: today).")
    parser.add_argument("--strict", action="store_true", help="Stale references fail the check.")
    parser.add_argument(
        "--root", type=Path, default=Path(__file__).resolve().parents[1],
        help="Skill root directory (default: inferred from script location).",
    )
    return parser.parse_args(argv)


def inspect(path: Path, today: date, threshold: int) -> Result:
    text = path.read_text(encoding="utf-8")
    line = LINE_RE.search(outside_fences(text))
    if not line:
        return Result(path, "MISSING", None, None)
    value = VALUE_RE.match(line.group(1))
    try:
        reviewed = date.fromisoformat(value.group(2)) if value else None
    except ValueError:
        reviewed = None
    if reviewed is None:
        return Result(path, "INVALID", None, None)

    age = (today - reviewed).days
    if age < 0:
        return Result(path, "FUTURE", reviewed, age)
    return Result(path, "STALE" if age > threshold else "FRESH", reviewed, age)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    as_of = args.as_of or date.today()

    references = args.root / "references"
    if not references.is_dir():
        print(f"ERROR: references directory not found: {references}", file=sys.stderr)
        return 2
    paths = sorted(references.rglob("*.md"))
    if not paths:
        print(f"ERROR: no references found under {references}", file=sys.stderr)
        return 2

    try:
        results = [inspect(path, as_of, args.threshold_days) for path in paths]
    except (OSError, UnicodeDecodeError) as exc:
        print(f"ERROR: cannot read a reference: {exc}", file=sys.stderr)
        return 2

    for result in results:
        rel = result.path.relative_to(args.root).as_posix()
        if result.reviewed is None:
            print(f"[{result.status:7}] {rel}")
        else:
            print(
                f"[{result.status:7}] {rel} "
                f"last_reviewed={result.reviewed.isoformat()} age={result.age_days}d"
            )

    counts = {status: sum(r.status == status for r in results) for status in ["FRESH", "STALE", "MISSING", "INVALID", "FUTURE"]}
    print(f"\nSummary (as of {as_of}): " + ", ".join(f"{k.lower()}={v}" for k, v in counts.items()))

    # Stale content is a review signal, not a structural failure, unless --strict.
    # Missing/invalid/future metadata is a package integrity failure.
    errors = counts["MISSING"] or counts["INVALID"] or counts["FUTURE"]
    if counts["STALE"] and not args.strict:
        print("Stale references are warnings; review them against official sources, then update "
              "last_reviewed. Use --strict to fail on them.")
    return 1 if errors or (args.strict and counts["STALE"]) else 0


if __name__ == "__main__":
    sys.exit(main())
