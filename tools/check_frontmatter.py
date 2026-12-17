#!/usr/bin/env python3
"""Catch frontmatter values that break YAML: tools/check_frontmatter.py FILE.md [FILE.md...]

Strict YAML rejects an unquoted value that
  - starts like a list or map and has text after it:  argument-hint: [a] [b]
  - holds ": " or " #":                                 description: Pick breadth: medium
Claude Code may tolerate these, but a parser that rejects the block drops every field
(model, tools, allowed-tools, disable-model-invocation), so quote such values instead.
Not a full YAML parser: python3 has none built in, and these two cases are the ones
seen in this repo. Exit 1 and one line per problem (file:line) if any is found.
"""
import re
import sys

KEY = re.compile(r"^([A-Za-z][\w-]*):[ \t]+(.+)$")


def flow_ends_at_close(v):
    """True when v is one whole [..] or {..} with nothing after it."""
    depth, quote = 0, None
    for i, ch in enumerate(v):
        if quote:
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
        elif ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
            if depth == 0:
                return not v[i + 1:].strip()
    return False


def problems(path):
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    m = re.match(r"---\r?\n(.*?)\r?\n---", text, re.S)
    if not m:
        return
    for n, line in enumerate(m.group(1).splitlines(), 2):
        km = KEY.match(line)
        if not km:
            continue
        key, v = km.group(1), km.group(2).strip()
        if v[0] in "'\"|>":
            continue
        if v[0] in "[{":
            if not flow_ends_at_close(v):
                yield f"{path}:{n}: {key} starts like a YAML list or map but has text after it; quote the value"
        elif ": " in v or " #" in v:
            yield f"{path}:{n}: {key} has ': ' or ' #' in an unquoted value; quote the value"


def main(paths):
    if not paths:
        print(__doc__.strip().splitlines()[0], file=sys.stderr)
        return 2
    bad = [p for path in paths for p in problems(path)]
    for p in bad:
        print(p)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
