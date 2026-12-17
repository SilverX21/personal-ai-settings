#!/usr/bin/env python3
"""Map changed files to the narrowest test command for each.

Reads the file tree (and, with --from-git, asks git which files changed); prints JSON {"commands": [...], "unmapped": [...], "skipped": [...]}.
Never emits a project-wide or workspace-wide command: a file with no test of its
own goes to "unmapped" and the caller must say so, not widen the run. A deleted
file or one that is not code has nothing to test, so it goes to "skipped" and is not reported.

  map_tests.py --from-git [--root DIR]
  map_tests.py [--root DIR] [--] PATH [PATH...]
"""
import argparse
import functools
import json
import os
import re
import shlex
import subprocess
import sys

# Reasons that mean "nothing to test here", as opposed to "a test is missing".
NOT_TESTABLE = ("deleted or missing", "not a code file")
SKIP_DIRS = {".git", "node_modules", "bin", "obj", ".venv", "venv", "__pycache__", "dist"}
JS_EXT = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")
JS_TEST = re.compile(r"\.(spec|test)\.[cm]?[jt]sx?$")
PY_TEST = re.compile(r"(^test_.+\.py$|.+_test\.py$)")
CS_TEST_STEM = re.compile(r"Tests?$")
DOTNET_LOGGER = "console;verbosity=minimal"
CS_TEST_DIR = re.compile(r"(^|/)[^/]*Tests?/")
PM_LOCKS = (("pnpm-lock.yaml", "pnpm"), ("yarn.lock", "yarn"), ("package-lock.json", "npm"),
            ("bun.lockb", "bun"), ("bun.lock", "bun"))
EXEC = {"pnpm": "pnpm exec", "yarn": "yarn", "npm": "npx", "bun": "bunx"}
NX = {**EXEC, "pnpm": "pnpm"}  # `pnpm nx` runs the local binary without `exec`


def ancestors(root, rel):
    """Directories from the file's own up to root, as absolute paths."""
    d = os.path.dirname(os.path.join(root, rel))
    while True:
        yield d
        if os.path.normpath(d) == os.path.normpath(root) or os.path.dirname(d) == d:
            return
        d = os.path.dirname(d)


def has(d, *names):
    return any(os.path.exists(os.path.join(d, n)) for n in names)


def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def package_manager(root, rel):
    for d in ancestors(root, rel):
        for lock, pm in PM_LOCKS:
            if has(d, lock):
                return pm
    return "npm"


@functools.lru_cache(maxsize=None)
def tree(root):
    """Every file under root (build/vendor dirs skipped) as a relative path; walked once per run."""
    out = []
    for cur, dirs, files in os.walk(root):
        dirs[:] = sorted(x for x in dirs if x not in SKIP_DIRS)
        out += [os.path.relpath(os.path.join(cur, n), root) for n in sorted(files)]
    return out


def find_named(root, names, near):
    """The file under root named in names that shares the longest directory prefix
    with `near`. Returns (path, None), or (None, "ambiguous") when several equally
    close files exist, or (None, None) when there is none."""
    hits = [h for h in tree(root) if os.path.basename(h) in names]
    if not hits:
        return None, None
    want = os.path.dirname(near).split(os.sep)

    def shared(h):
        n = 0
        for a, b in zip(os.path.dirname(h).split(os.sep), want):
            if a != b:
                break
            n += 1
        return n
    best = max(shared(h) for h in hits)
    top = [h for h in hits if shared(h) == best]
    return (top[0], None) if len(top) == 1 else (None, "ambiguous")


def arg(path):
    """A path as one shell word that cannot be read as an option."""
    return shlex.quote("./" + path if path.startswith("-") else path)


def rel(root, path):
    return os.path.relpath(path, root)


def js_spec(root, f):
    d, name = os.path.split(f)
    if JS_TEST.search(f):
        return f
    if os.path.basename(d) == "__tests__":
        # Jest runs any file here, but a helper is not a test. Treat a plain-named file
        # as one only when the source it would test sits next to the folder.
        stem = re.sub(r"\.(spec|test)$", "", os.path.splitext(name)[0])
        parent = os.path.dirname(d)
        return f if any(os.path.isfile(os.path.join(root, parent, stem + e)) for e in JS_EXT) else None
    stem = os.path.splitext(name)[0]
    cands = [os.path.join(d, f"{stem}.{kind}{ext}") for kind in ("spec", "test") for ext in JS_EXT]
    td = os.path.join(root, d, "__tests__")
    if os.path.isdir(td):
        cands += [os.path.join(d, "__tests__", n) for n in sorted(os.listdir(td)) if os.path.splitext(n)[0] in (stem, stem + ".spec", stem + ".test")]
    return next((c for c in cands if os.path.isfile(os.path.join(root, c))), None)


def js_runner(root, f):
    """(kind, project) for the nearest runner marker above f, or (None, None)."""
    dirs = list(ancestors(root, f))
    if any(has(d, "nx.json") for d in dirs):
        # The Nx project owns the file, even when a runner config sits closer to it.
        d = next((d for d in dirs if has(d, "project.json")), None)
        if d:
            name = read_json(os.path.join(d, "project.json")).get("name") \
                or read_json(os.path.join(d, "package.json")).get("name") or os.path.basename(d)
            return "nx", name
    for d in dirs:
        if any(n.startswith(("vitest.config.", "vitest.workspace.")) for n in os.listdir(d)):
            return "vitest", None
        if any(n.startswith("jest.config.") for n in os.listdir(d)) or "jest" in read_json(os.path.join(d, "package.json")):
            return "jest", None
    return None, None


def map_js(root, f):
    kind, proj = js_runner(root, f)
    if not kind:
        return None, "no nx/vitest/jest marker above this file"
    spec = js_spec(root, f)
    if not spec:
        return None, "no spec/test file found next to it"
    pm = package_manager(root, f)
    q = arg(spec)
    if kind == "nx":
        return f"{NX[pm]} nx test {shlex.quote(proj)} -- {q}", None
    if kind == "vitest":
        return f"{EXEC[pm]} vitest run {q} --no-coverage", None
    return f"{EXEC[pm]} jest {q}", None


def dotnet_target(root, f):
    """Nearest .csproj above f; else the nearest .sln/.slnx (a filter on a solution still builds all of it)."""
    for exts in ((".csproj",), (".sln", ".slnx")):
        for d in ancestors(root, f):
            hits = sorted(n for n in os.listdir(d) if n.endswith(exts))
            if hits:
                return rel(root, os.path.join(d, hits[0]))
    return None


def map_cs(root, f):
    stem = os.path.splitext(os.path.basename(f))[0]
    posix = f.replace(os.sep, "/")
    if CS_TEST_STEM.search(stem):
        test_file = f
    elif CS_TEST_DIR.search(posix):
        return None, "support file in a test project, not a test class"
    else:
        test_file, why = find_named(root, {f"{stem}Tests.cs", f"{stem}Test.cs"}, f)
        if why:
            return None, f"several {stem}Tests.cs files are equally close"
        if not test_file:
            return None, f"no {stem}Tests.cs found"
    target = dotnet_target(root, test_file)
    if not target:
        return None, "no .csproj or .sln above the test file"
    cls = os.path.splitext(os.path.basename(test_file))[0]
    # ".Cls." matches the whole class name, so MyCls and Cls2 are not pulled in.
    # Without a namespace the full name starts with "Cls.", so the leading dot is dropped.
    try:
        with open(os.path.join(root, test_file), encoding="utf-8-sig", errors="replace") as fh:
            src = fh.read()
    except OSError:
        return None, "cannot read the test file"
    if not re.search(rf"\b(class|record|struct)\s+{re.escape(cls)}\b", src):
        # Otherwise the filter matches nothing and dotnet test exits 0 having run no test.
        return None, f"no class {cls} in {os.path.basename(test_file)}"
    has_ns = re.search(r"^\s*namespace\s", src, re.M) is not None
    flt = f"FullyQualifiedName~{'.' if has_ns else ''}{cls}."
    # Minimal console verbosity keeps only failures and the summary (VSTest option).
    return f"dotnet test {arg(target)} --filter {shlex.quote(flt)} --logger {shlex.quote(DOTNET_LOGGER)}", None


def map_py(root, f):
    if not any(has(d, "pyproject.toml", "pytest.ini", "setup.cfg", "conftest.py") for d in ancestors(root, f)):
        return None, "no pytest marker above this file"
    name = os.path.basename(f)
    if PY_TEST.match(name):
        return f"python3 -m pytest {arg(f)}", None
    stem = os.path.splitext(name)[0]
    hit, why = find_named(root, {f"test_{stem}.py", f"{stem}_test.py"}, f)
    if why:
        return None, f"several test files for {stem}.py are equally close"
    if not hit:
        return None, f"no test_{stem}.py found"
    return f"python3 -m pytest {arg(hit)}", None


def map_file(root, f):
    if not os.path.isfile(os.path.join(root, f)):
        return None, "deleted or missing"
    ext = os.path.splitext(f)[1]
    if ext in JS_EXT:
        return map_js(root, f)
    if ext == ".cs":
        return map_cs(root, f)
    if ext == ".py":
        return map_py(root, f)
    return None, "not a code file"


def git_files(root):
    def run(*a):
        r = subprocess.run(["git", "-C", root, *a], capture_output=True)  # -z: names come back raw, not quoted
        return [n.decode("utf-8", "surrogateescape") for n in r.stdout.split(b"\0") if n] if r.returncode == 0 else None
    changed = run("diff", "--name-only", "-z", "HEAD")
    if changed is None:  # no commits yet
        changed = run("diff", "--name-only", "-z", "--cached") or []
    return changed + (run("ls-files", "-z", "--others", "--exclude-standard") or [])


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from-git", action="store_true")
    ap.add_argument("--root")
    ap.add_argument("paths", nargs="*")
    a = ap.parse_args(argv)
    if a.from_git == bool(a.paths):
        ap.error("give --from-git or paths, not both and not neither")
    root = a.root or os.getcwd()
    if a.from_git:  # git prints paths relative to the repo top, so that is the root
        top = subprocess.run(["git", "-C", root, "rev-parse", "--show-toplevel"], capture_output=True, text=True)
        if top.returncode != 0:
            print("error: not a git repository", file=sys.stderr)
            return 2
        root = top.stdout.strip()
    root = os.path.abspath(root)
    files = git_files(root) if a.from_git else a.paths
    commands, unmapped, skipped, seen = [], [], [], set()
    for f in dict.fromkeys(files):
        r = os.path.relpath(os.path.abspath(os.path.join(root, f)), root)  # joins relative paths, keeps absolute ones
        if r == ".." or r.startswith(".." + os.sep):
            unmapped.append({"file": f, "reason": "outside the root"})
            continue
        cmd, why = map_file(root, r)
        if cmd is None:
            (skipped if why in NOT_TESTABLE else unmapped).append({"file": f, "reason": why})
        elif cmd not in seen:
            seen.add(cmd)
            commands.append({"file": f, "cmd": cmd})
    json.dump({"commands": commands, "unmapped": unmapped, "skipped": skipped}, sys.stdout, indent=2)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
