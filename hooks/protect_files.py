"""Claude PreToolUse policy for direct file edits. No file contents are read."""

import json
from pathlib import Path
import subprocess
import sys


LOCKS = {"package-lock.json", "npm-shrinkwrap.json", "packages.lock.json",
         "bun.lockb", "pnpm-lock.yaml", ".terraform.lock.hcl"}
TEMPLATES = (".example", ".sample", ".template", ".dist")


def block(reason):
    print(f"Blocked: {reason}. Ask the user before proceeding.", file=sys.stderr)
    sys.exit(2)


def committed(path):
    # Find the repository even for a deleted file or a new migrations directory.
    root = next((p for p in path.parents if (p / ".git").exists()), None)
    if root is None:
        return False

    def git(*args):
        return subprocess.run(["git", "-C", str(root), *args], capture_output=True,
                              timeout=3, check=True).stdout

    # An unborn branch has no tree. Never mistake a broken HEAD for a new file.
    if not git("rev-parse", "--revs-only", "HEAD").strip():
        branch = git("symbolic-ref", "-q", "HEAD").strip()
        if git("for-each-ref", "--format=%(refname)", branch).strip():
            raise ValueError("Unreadable branch")
        return False
    spec = path.relative_to(root).as_posix().casefold()
    names = git("ls-tree", "-r", "-z", "--name-only", "HEAD").split(b"\0")
    return any(name.decode("utf-8", "surrogateescape").casefold() == spec for name in names)


def check(path):
    name = path.name.casefold()
    if name == ".env" or (name.startswith(".env.") and not name.endswith(TEMPLATES)):
        block(f"{path} may contain secrets")
    if name in LOCKS or name.endswith(".lock"):
        block(f"{path} is a generated lockfile")
    if name.endswith(".tfstate") or ".tfstate." in name:
        block(f"{path} is Terraform state")
    if (path.parent.name.casefold() == "migrations" and name.endswith(".cs")
            and not name.endswith("modelsnapshot.cs") and committed(path)):
        block(f"{path} is a committed migration. Add a new migration instead")


def main():
    event = json.load(sys.stdin)
    tool = event["tool_name"]
    if not isinstance(tool, str) or not tool.strip():
        block("Invalid tool name")
    if tool not in {"Edit", "Write", "MultiEdit", "NotebookEdit"}:
        return
    key = "notebook_path" if tool == "NotebookEdit" else "file_path"
    value = event["tool_input"][key]
    if not isinstance(value, str) or not value.strip() or any(ord(c) < 32 for c in value):
        block("Invalid edit path")
    base = Path(event.get("cwd", Path.cwd()))
    if not base.is_absolute():
        block("Invalid working directory")
    path = base / Path(value).expanduser()
    check(path)
    # Non-strict resolve alone can silently return a symlink loop on Python 3.13+.
    try:
        resolved = path.resolve(strict=True)
    except FileNotFoundError:
        resolved = path.resolve()
    if resolved != path:
        check(resolved)


if __name__ == "__main__":
    try:
        main()
    except (KeyError, TypeError, ValueError, OSError, RuntimeError, subprocess.SubprocessError):
        block("Cannot validate edit input, path or Git history")
