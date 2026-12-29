#!/usr/bin/env python3
"""Compose and sync global AI instruction files from AGENTS.md and adapters/.

Supports dry-run checks/plans by default and gated atomic apply with verified
timestamped backups. Never prints raw file contents, credentials, or secrets,
and never modifies ~/.codex/agents, ~/.codex/config.toml, ~/.claude/settings.json,
or installed skill trees.

Exit codes:
  check: 0 = all targets match, 1 = drift or missing, 2 = error
  plan:  0 = no changes needed, 1 = changes proposed, 2 = error
  apply: 0 = applied or already current, 2 = refused/error (missing or bad --confirm)
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import tempfile

ALL_TARGETS = ("claude", "codex", "antigravity", "home", "opencode")


@dataclass(frozen=True)
class TargetSpec:
    name: str
    rel_dest: Path
    suffix_rel: Path | None
    separator: str
    expand_repo: bool
    backup_name: str


TARGETS: dict[str, TargetSpec] = {
    "claude": TargetSpec(
        name="claude",
        rel_dest=Path(".claude/CLAUDE.md"),
        suffix_rel=None,
        separator="",
        expand_repo=False,
        backup_name="claude-CLAUDE.md.bak",
    ),
    "codex": TargetSpec(
        name="codex",
        rel_dest=Path(".codex/AGENTS.md"),
        suffix_rel=Path("adapters/codex/AGENTS.suffix.md.in"),
        separator="\n\n",
        expand_repo=True,
        backup_name="codex-AGENTS.md.bak",
    ),
    "antigravity": TargetSpec(
        name="antigravity",
        rel_dest=Path(".gemini/config/AGENTS.md"),
        suffix_rel=Path("adapters/antigravity/AGENTS.suffix.md"),
        separator="\n\n",
        expand_repo=False,
        backup_name="antigravity-AGENTS.md.bak",
    ),
    "home": TargetSpec(
        name="home",
        rel_dest=Path("AGENTS.md"),
        suffix_rel=Path("adapters/antigravity/AGENTS.suffix.md"),
        separator="\n\n",
        expand_repo=False,
        backup_name="home-AGENTS.md.bak",
    ),
    "opencode": TargetSpec(
        name="opencode",
        rel_dest=Path(".config/opencode/AGENTS.md"),
        suffix_rel=Path("adapters/opencode/AGENTS.suffix.md"),
        separator="\n",
        expand_repo=False,
        backup_name="opencode-AGENTS.md.bak",
    ),
}


class SyncError(ValueError):
    """Fixed diagnostic safe to display without leaking file contents."""


def sha256_hex(data: bytes) -> str:
    return sha256(data).hexdigest()


def sha256_prefix(data: bytes, length: int = 16) -> str:
    return sha256_hex(data)[:length]


def render_target(repo: Path, spec: TargetSpec) -> bytes:
    kernel_path = repo / "AGENTS.md"
    try:
        kernel = kernel_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SyncError(f"cannot read canonical kernel {kernel_path}: {type(exc).__name__}") from None
    if not kernel.strip():
        raise SyncError(f"canonical kernel is empty: {kernel_path}")

    body = kernel.rstrip("\n")
    if spec.suffix_rel is None:
        return (body + "\n").encode("utf-8")

    suffix_path = repo / spec.suffix_rel
    try:
        suffix = suffix_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SyncError(f"cannot read adapter suffix {suffix_path}: {type(exc).__name__}") from None
    if not suffix.strip():
        raise SyncError(f"adapter suffix is empty: {suffix_path}")

    if spec.expand_repo:
        suffix = suffix.replace("{repo}", str(repo.resolve()))

    rendered = body + spec.separator + suffix.lstrip("\n").rstrip("\n") + "\n"
    return rendered.encode("utf-8")


@dataclass
class TargetStatus:
    name: str
    dest: Path
    status: str  # current | missing | drifted | error
    desired_bytes: bytes | None
    desired_sha: str | None
    actual_sha: str | None
    actual_size: int | None
    error: str | None = None

    @property
    def action(self) -> str:
        if self.status == "current":
            return "keep"
        if self.status == "missing":
            return "create"
        if self.status == "drifted":
            return "update"
        return "error"

    def to_dict(self) -> dict[str, object]:
        return {
            "target": self.name,
            "dest": str(self.dest),
            "status": self.status,
            "action": self.action,
            "actual_sha256": self.actual_sha[:16] if self.actual_sha else None,
            "desired_sha256": self.desired_sha[:16] if self.desired_sha else None,
            "actual_bytes": self.actual_size,
            "desired_bytes": len(self.desired_bytes) if self.desired_bytes is not None else None,
            "error": self.error,
        }


def inspect_targets(home: Path, repo: Path, selected: list[str]) -> list[TargetStatus]:
    results: list[TargetStatus] = []
    for name in selected:
        spec = TARGETS[name]
        dest = home / spec.rel_dest
        try:
            desired = render_target(repo, spec)
        except SyncError as exc:
            results.append(TargetStatus(name, dest, "error", None, None, None, None, str(exc)))
            continue

        desired_sha = sha256_hex(desired)
        if dest.is_symlink():
            results.append(
                TargetStatus(
                    name, dest, "error", desired, desired_sha, None, None,
                    f"refusing symlink destination: {dest}",
                )
            )
            continue
        if dest.exists() and not dest.is_file():
            results.append(
                TargetStatus(
                    name, dest, "error", desired, desired_sha, None, None,
                    f"destination is not a regular file: {dest}",
                )
            )
            continue
        try:
            actual = dest.read_bytes()
        except FileNotFoundError:
            results.append(TargetStatus(name, dest, "missing", desired, desired_sha, None, None))
            continue
        except OSError as exc:
            results.append(
                TargetStatus(
                    name, dest, "error", desired, desired_sha, None, None,
                    f"cannot read destination {dest}: {type(exc).__name__}",
                )
            )
            continue

        actual_sha = sha256_hex(actual)
        status = "current" if actual == desired else "drifted"
        results.append(TargetStatus(name, dest, status, desired, desired_sha, actual_sha, len(actual)))
    return results


def confirm_token(home: Path, repo: Path, statuses: list[TargetStatus]) -> str:
    payload = {
        "home": str(home.resolve()),
        "repo": str(repo.resolve()),
        "items": [
            {
                "target": s.name,
                "dest": str(s.dest),
                "action": s.action,
                "actual_sha256": s.actual_sha,
                "desired_sha256": s.desired_sha,
            }
            for s in statuses
        ],
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return sha256_hex(raw)[:16]


def atomic_write(dest: Path, data: bytes, mode: int = 0o644) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{dest.name}.sync.", dir=dest.parent)
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp_path, mode)
        os.replace(tmp_path, dest)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def create_backup(backup_root: Path, statuses: list[TargetStatus]) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup_dir = backup_root / f"{stamp}-sync-ai-config"
    suffix = 0
    while backup_dir.exists():
        suffix += 1
        backup_dir = backup_root / f"{stamp}-{suffix}-sync-ai-config"

    backup_root.mkdir(parents=True, exist_ok=True)
    backup_dir.mkdir(mode=0o700, exist_ok=False)
    os.chmod(backup_dir, 0o700)

    checksum_lines: list[str] = []
    restore_steps: list[str] = []
    for item in statuses:
        if item.action == "keep":
            continue
        spec = TARGETS[item.name]
        if item.status == "drifted":
            existing = item.dest.read_bytes()
            bak_path = backup_dir / spec.backup_name
            atomic_write(bak_path, existing, mode=0o600)
            checksum_lines.append(f"{sha256_hex(existing)}  {spec.backup_name}")
            restore_steps.append(
                f"cp {bak_path.name} '{item.dest}' && chmod 644 '{item.dest}'"
            )
        elif item.status == "missing":
            restore_steps.append(f"# '{item.dest}' did not exist before sync (rm '{item.dest}')")

    if checksum_lines:
        atomic_write(backup_dir / "SHA256SUMS", ("\n".join(checksum_lines) + "\n").encode("utf-8"), mode=0o600)

    readme = [
        "# sync_ai_config Backup",
        "",
        f"Created (UTC): {stamp}",
        "",
        "## Rollback",
        "",
        "```sh",
        f"cd '{backup_dir}'",
    ]
    if checksum_lines:
        readme.append("shasum -a 256 -c SHA256SUMS")
    readme.extend(restore_steps)
    readme.extend(["```", ""])
    atomic_write(backup_dir / "README.md", "\n".join(readme).encode("utf-8"), mode=0o600)
    return backup_dir


def format_report(command: str, statuses: list[TargetStatus], token: str | None) -> str:
    lines: list[str] = []
    for item in statuses:
        if item.status == "error":
            lines.append(f"ERROR    [{item.name}] {item.error}")
        elif item.status == "current":
            lines.append(
                f"OK       [{item.name}] current ({item.actual_size} B, sha256:{item.actual_sha[:16]}) {item.dest}"
            )
        elif item.status == "missing":
            lines.append(
                f"MISSING  [{item.name}] {item.action} -> {len(item.desired_bytes)} B "
                f"(sha256:{item.desired_sha[:16]}) {item.dest}"
            )
        else:
            lines.append(
                f"DRIFT    [{item.name}] {item.action} {item.actual_size} B -> {len(item.desired_bytes)} B "
                f"(sha256:{item.actual_sha[:16]} -> {item.desired_sha[:16]}) {item.dest}"
            )
    changed = sum(1 for s in statuses if s.status in ("missing", "drifted"))
    errors = sum(1 for s in statuses if s.status == "error")
    lines.append(f"Summary: {changed} change(s), {errors} error(s)")
    if command in ("plan", "apply") and changed > 0 and errors == 0 and token:
        lines.append(f"Confirm token: --confirm {token}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    default_repo = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("command", choices=("check", "plan", "apply"))
    parser.add_argument("--home", type=Path, default=Path.home(), help="target home directory")
    parser.add_argument("--repo", type=Path, default=default_repo, help="personal-ai-settings repo root")
    parser.add_argument(
        "--target",
        action="append",
        choices=("all", *ALL_TARGETS),
        help="target tool surface(s) to inspect or sync (default: all)",
    )
    parser.add_argument("--backup-dir", type=Path, help="parent directory for timestamped backups (apply only)")
    parser.add_argument("--confirm", help="confirmation token from plan (required for apply)")
    parser.add_argument("--json", action="store_true", help="output JSON report")
    args = parser.parse_args(argv)

    if args.command != "apply" and (args.confirm is not None or args.backup_dir is not None):
        parser.error("--confirm and --backup-dir are only valid with apply")

    raw_targets = args.target or ["all"]
    selected = list(ALL_TARGETS) if "all" in raw_targets else list(dict.fromkeys(raw_targets))

    statuses = inspect_targets(args.home, args.repo, selected)
    errors = [s for s in statuses if s.status == "error"]
    changes = [s for s in statuses if s.status in ("missing", "drifted")]
    token = None if errors else confirm_token(args.home, args.repo, statuses)

    if args.command in ("check", "plan"):
        exit_code = 2 if errors else (1 if changes else 0)
        if args.json:
            print(
                json.dumps(
                    {
                        "command": args.command,
                        "exit_code": exit_code,
                        "confirm_token": token if (args.command == "plan" and changes and not errors) else None,
                        "targets": [s.to_dict() for s in statuses],
                    },
                    indent=2,
                )
            )
        else:
            print(format_report(args.command, statuses, token))
        return exit_code

    # apply
    if errors:
        print(format_report("apply", statuses, None))
        return 2
    if not changes:
        print(format_report("apply", statuses, None))
        return 0
    if args.confirm != token:
        print(format_report("apply", statuses, token))
        print("Refused: supply the exact --confirm token from plan to apply changes.", file=sys.stderr)
        return 2

    backup_root = args.backup_dir or (args.home / "Backups" / "AI-Settings")
    backup_dir = create_backup(backup_root, statuses)
    for item in changes:
        assert item.desired_bytes is not None
        atomic_write(item.dest, item.desired_bytes, mode=0o644)
        written = item.dest.read_bytes()
        if sha256_hex(written) != item.desired_sha:
            print(f"ERROR    [{item.name}] post-write hash mismatch at {item.dest}", file=sys.stderr)
            return 2

    print(f"Backup: {backup_dir}")
    for item in changes:
        print(f"APPLIED  [{item.name}] {item.action} -> sha256:{item.desired_sha[:16]} {item.dest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
