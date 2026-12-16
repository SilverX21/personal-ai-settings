#!/usr/bin/env python3
"""Pure helpers for ado-deliver: parse an Azure DevOps remote URL, name branches and commits.

  ado_remote.py parse <url>                      -> {"org_url","project","repo"}
  ado_remote.py wi-from-branch <branch>          -> work item id, exit 1 if none
  ado_remote.py wi-from-commits                  -> work item id from "#N" in commit text on stdin, exit 1 if none
  ado_remote.py wi-id <id>                       -> the id if it is 1-7 digits (a leading # is dropped)
  ado_remote.py wi-type <type>                   -> the type if it is a known work item type
  ado_remote.py slug <type> <text>               -> <type>/<short-description>
  ado_remote.py commit-msg <type> <scope> <wi> <message>
                                                 -> type(scope): #wi message  (scope/wi may be "")

Reads nothing but its arguments and runs nothing. Exit 2 on bad input.
"""
import json
import re
import sys
import unicodedata
from urllib.parse import unquote, urlsplit

WI_TYPES = ("Task", "Bug", "User Story", "Issue", "Epic", "Feature", "Product Backlog Item", "Requirement")
SAFE_NAME = re.compile(r"[^\W][\w .-]*|\.[\w .-]*")  # letters (any script), digits, space . _ -; no shell characters
TYPES = ("feat", "fix", "docs", "chore", "refactor", "test", "perf", "build", "ci", "style", "revert")


class Err(Exception):
    pass


def redact(url):
    return re.sub(r"//[^/@]*@", "//", url)


def parse(url):
    url = url.strip()
    org = project = repo = None
    m = re.fullmatch(r"(?:ssh://)?(?:[\w.-]+@)?(?:ssh\.dev\.azure\.com|vs-ssh\.visualstudio\.com)(?::\d+)?[:/]v3/([^/]+)/([^/]+)/([^/]+?)/?", url)
    if m:
        org, project, repo = m.groups()
    else:
        u = urlsplit(url)
        host = (u.hostname or "").lower()
        parts = [unquote(p) for p in u.path.split("/") if p]
        if u.scheme in ("https", "http") and "_git" in parts:
            g = parts.index("_git")
            before, after = parts[:g], parts[g + 1:]
            if host == "dev.azure.com" and before and len(after) == 1:
                org, project, repo = before[0], (before[1] if len(before) > 1 else after[0]), after[0]
            elif host.endswith(".visualstudio.com") and len(after) == 1:
                org = host[: -len(".visualstudio.com")]
                before = [b for b in before if b.lower() != "defaultcollection"]
                project, repo = (before[0] if before else after[0]), after[0]
    if not (org and project and repo):
        raise Err(f"not an Azure DevOps remote: {redact(url)}")
    org, project, repo = unquote(org), unquote(project), re.sub(r"\.git$", "", unquote(repo))
    for label, v in (("organization", org), ("project", project), ("repository", repo)):
        if not SAFE_NAME.fullmatch(v):
            raise Err(f"unsafe characters in the {label} name of {redact(url)}")
    return {"org_url": f"https://dev.azure.com/{org}", "project": project, "repo": repo}


EXPLICIT_WI = re.compile(r"#(\d{1,7})(?!\d)|(?:^|[-_])(?:wi|task|bug|pbi|us|story)[-_]?(\d{1,7})(?![A-Za-z0-9])", re.I)
LEADING_NUM = re.compile(r"(\d{1,7})(?:[-_].*)?")
NOT_AN_ID = re.compile(r"\d+\.\d|\d{4}-\d{2}|(?:19|20)\d{2}$")  # version, date, or a segment that is just a year


def wi_from_branch(branch):
    """Explicit forms (#N, wi-N, task-N ...) win in any segment; a bare leading number
    counts unless it looks like a version, a date or a year."""
    segs = branch.split("/")
    for seg in segs:
        m = EXPLICIT_WI.search(seg)
        if m:
            return m.group(1) or m.group(2)
    for seg in segs:
        m = LEADING_NUM.fullmatch(seg)
        if m and not NOT_AN_ID.match(seg):
            return m.group(1)
    return None


def wi_from_commits(text):
    m = re.search(r"(?<![\w&])#(\d{1,7})(?!\d)", text)
    return m.group(1) if m else None


def wi_id(v):
    v = v.strip().lstrip("#")
    if not re.fullmatch(r"\d{1,7}", v):
        raise Err(f"work item id must be 1-7 digits, got '{v}'")
    return v


def wi_type(v):
    if v not in WI_TYPES:
        raise Err(f"unknown work item type '{v}' (use one of: {', '.join(WI_TYPES)})")
    return v


def check_type(t):
    if t not in TYPES:
        raise Err(f"unknown commit type '{t}' (use one of: {', '.join(TYPES)})")


def slug(t, text):
    check_type(t)
    s = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    if len(s) > 40:
        cut = s[:40]
        if s[40] != "-" and "-" in cut:  # cut inside a word: drop the partial word only
            cut = cut.rsplit("-", 1)[0]
        s = cut.rstrip("-")
    if not s:
        raise Err("nothing left to build a branch name from")
    return f"{t}/{s}"


def commit_msg(t, scope, wi, msg):
    check_type(t)
    msg = msg.strip()
    if not msg or "\n" in msg:
        raise Err("message must be one non-empty line")
    if scope and not re.fullmatch(r"[A-Za-z0-9._/-]+", scope):
        raise Err(f"bad scope '{scope}'")
    wi = wi_id(wi) if wi else ""
    head = f"{t}({scope})" if scope else t
    return f"{head}: #{wi} {msg}" if wi else f"{head}: {msg}"


def print_value(value):
    print(value)
    return 0


def print_if_found(value):
    """Print value and exit 0, or print nothing and exit 1 when there is none."""
    if value:
        print(value)
    return 0 if value else 1


# command -> (argument count after the command, handler returning the exit code)
COMMANDS = {
    "parse": (1, lambda a: (json.dump(parse(a[0]), sys.stdout), print(), 0)[2]),
    "wi-from-branch": (1, lambda a: print_if_found(wi_from_branch(a[0]))),
    "wi-from-commits": (0, lambda a: print_if_found(wi_from_commits(sys.stdin.read()))),
    "wi-id": (1, lambda a: print_value(wi_id(a[0]))),
    "wi-type": (1, lambda a: print_value(wi_type(a[0]))),
    "slug": (2, lambda a: print_value(slug(*a))),
    "commit-msg": (4, lambda a: print_value(commit_msg(*a))),
}


def main(a):
    try:
        spec = COMMANDS.get(a[0]) if a else None
        if spec and len(a) - 1 == spec[0]:
            return spec[1](a[1:])
        print(__doc__, file=sys.stderr)
        return 2
    except Err as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
