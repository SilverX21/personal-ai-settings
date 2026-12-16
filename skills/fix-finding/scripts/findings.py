#!/usr/bin/env python3
"""Read and update the findings table of a review file.

The table format is defined in best-practices/code-review.md: a Markdown table
whose header has "#", "Criticality" and "Status" columns. Columns are found by
header name, so order does not matter.

  findings.py list-open <file> [--ids]   open findings as JSON (--ids: only the ids)
  findings.py set-status <file> <id> <status>
  findings.py all-resolved <file>        exit 0 if every finding is closed, 1 if not

Only the Status cell of one row is ever rewritten; every other byte of the file
(including CRLF line ends) is kept. On any error the file is left untouched.
"""
import json
import os
import re
import sys
import tempfile

CLOSED = re.compile(r"^(fixed|wontfix|won['’]t fix|done)", re.I)


class Err(Exception):
    pass


class Usage(Exception):
    """Wrong command or argument count: print the help text."""


def cells(line):
    """Spans (start, end) of each cell. Pipes inside backticks or after a backslash do not split."""
    pipes, in_code, i = [], False, 0
    while i < len(line):
        c = line[i]
        if c == "\\":
            i += 2
            continue
        if c == "`":
            # A backtick opens a code span only if another one closes it on this line.
            if in_code or "`" in line[i + 1:]:
                in_code = not in_code
        elif c == "|" and not in_code:
            pipes.append(i)
        i += 1
    if not pipes or line[:pipes[0]].strip():
        return None  # not a table row
    bounds = pipes + ([] if line[pipes[-1] + 1:].strip() == "" else [len(line)])
    return [(a + 1, b) for a, b in zip(bounds, bounds[1:])]


def is_separator(line, spans):
    return bool(spans) and all(re.fullmatch(r"\s*:?-{3,}:?\s*", line[a:b]) for a, b in spans)


def read_rows(lines, start, head):
    """Rows of the table body that begins at lines[start]. Returns (rows, index after the body)."""
    col = {name: n for n, name in enumerate(head)}
    rows, j = [], start
    while j < len(lines):
        row = lines[j].rstrip("\r\n")
        rs = cells(row)
        if not rs:
            break
        if len(rs) != len(head):  # an unescaped | shifts every later column
            raise Err(f"line {j + 1}: row has {len(rs)} cells, header has {len(head)} (escape a pipe as \\|)")

        def get(name):
            return row[rs[col[name]][0]:rs[col[name]][1]].strip() if name in col else ""
        fid = get("#").lstrip("#").strip()
        if not fid:
            raise Err(f"line {j + 1}: empty finding id")
        rows.append({
            "id": fid, "criticality": get("criticality"), "type": get("type"),
            "finding": get("finding"), "location": get("file:line"), "effort": get("effort"),
            "status": get("status"), "line": j + 1, "_span": rs[col["status"]],
        })
        j += 1
    return rows, j


def parse(text):
    """Return (lines, rows). Each row: dict(id, criticality, ..., status, line, _span)."""
    lines = text.splitlines(keepends=True)
    rows = []
    i = 0
    while i < len(lines):
        body = lines[i].rstrip("\r\n")
        spans = cells(body)
        head = [body[a:b].strip().lower() for a, b in spans] if spans else []
        if "#" in head and "criticality" in head:
            if "status" not in head:
                raise Err(f"line {i + 1}: findings table has no Status column")
            nxt = lines[i + 1].rstrip("\r\n") if i + 1 < len(lines) else ""
            if is_separator(nxt, cells(nxt) or []):
                got, i = read_rows(lines, i + 2, head)
                for r in got:
                    first = next((x for x in rows if x["id"] == r["id"]), None)
                    if first:
                        raise Err(f"duplicate finding id {r['id']} (lines {first['line']} and {r['line']})")
                    rows.append(r)
                continue
        i += 1
    return lines, rows


def is_open(status):
    return not CLOSED.match(status.strip())


def load(path):
    try:
        with open(path, encoding="utf-8", newline="") as f:
            return f.read()
    except OSError as e:
        raise Err(f"cannot read {path}: {e.strerror}")


def public(r):
    return {k: v for k, v in r.items() if not k.startswith("_")}


def cmd_list_open(path, ids_only):
    _, rows = parse(load(path))
    out = [public(r) for r in rows if is_open(r["status"])]
    json.dump([r["id"] for r in out] if ids_only else out, sys.stdout, indent=2)
    print()
    return 0


def cmd_set_status(path, fid, status):
    if "\n" in status or "\r" in status:
        raise Err("status must be one line")
    path = os.path.realpath(path)  # write through a symlink instead of replacing it
    text = load(path)
    lines, rows = parse(text)
    fid = fid.lstrip("#")
    row = next((r for r in rows if r["id"] == fid), None)
    if not row:
        raise Err(f"no finding with id {fid}")
    old = lines[row["line"] - 1]
    a, b = row["_span"]
    lines[row["line"] - 1] = old[:a] + " " + status.strip().replace("|", "\\|") + " " + old[b:]
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(path)))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write("".join(lines))
        os.chmod(tmp, os.stat(path).st_mode & 0o7777)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise
    return 0


def cmd_all_resolved(path):
    _, rows = parse(load(path))
    if not rows:
        print("no findings in file")
        return 1
    left = [r["id"] for r in rows if is_open(r["status"])]
    print("all resolved" if not left else "open: " + " ".join(left))
    return 1 if left else 0


def list_open(a):
    if len(a) == 2 and a[1] != "--ids":
        raise Usage
    return cmd_list_open(a[0], len(a) == 2)


# command -> (argument counts accepted after the command, handler)
COMMANDS = {
    "list-open": ((1, 2), list_open),
    "set-status": ((3,), lambda a: cmd_set_status(*a)),
    "all-resolved": ((1,), lambda a: cmd_all_resolved(*a)),
}


def main(argv):
    try:
        spec = COMMANDS.get(argv[0]) if argv else None
        if not spec or len(argv) - 1 not in spec[0]:
            raise Usage
        return spec[1](argv[1:])
    except Usage:
        print(__doc__, file=sys.stderr)
        return 2
    except Err as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
