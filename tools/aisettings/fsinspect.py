"""Read-only filesystem inspection that never follows links.

Every function here only calls lstat/readlink/scandir/open-for-read. Symlinks and
Windows reparse points (junctions included) are reported, never traversed.
"""

from __future__ import annotations

import errno
import hashlib
import os
import stat
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO, Literal

PathKind = Literal["missing", "symlink", "reparse", "dir", "file", "other", "unreadable"]
Verdict = Literal["identical", "line-endings-only", "divergent", "incomplete"]

# Finder/Python noise that says nothing about a component's content.
IGNORED_NAMES = frozenset({".DS_Store", "__pycache__"})
MAX_TREE_ENTRIES = 20_000
MAX_NORMALIZED_BYTES = 8 * 1024 * 1024
MAX_HASH_BYTES = 64 * 1024 * 1024
# Signatures that record that an entry was NOT read: equal placeholders prove nothing.
UNINSPECTED = frozenset({"unreadable", "too-large", "other", "reparse", "missing"})
_REPARSE_FLAG = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
# POSIX only. Windows has neither flag, and its named pipes live outside the filesystem
# namespace (\\.\pipe\), so a plain open cannot block on one there.
_NONBLOCK = getattr(os, "O_NONBLOCK", 0)
_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_BINARY = getattr(os, "O_BINARY", 0)


class NotRegularFile(OSError):
    """What was opened is a FIFO, device, directory or other non-regular file."""


def open_regular(path: Path, *, follow_links: bool = False) -> BinaryIO:
    """Open for reading only if `path` is a regular file; raise NotRegularFile otherwise.

    O_NONBLOCK keeps open() from waiting on a FIFO, and fstat checks what was actually
    opened, so a file swapped for a pipe, device or link after lstat is refused.
    """
    flags = os.O_RDONLY | _NONBLOCK | _BINARY | (0 if follow_links else _NOFOLLOW)
    fd = os.open(path, flags)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise NotRegularFile(errno.EINVAL, "not a regular file")
        return os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise


def read_prefix(path: Path, limit: int, *, follow_links: bool = False) -> bytes:
    """Up to limit + 1 bytes, so callers can tell 'exactly limit' from 'larger'."""
    with open_regular(path, follow_links=follow_links) as handle:
        return handle.read(limit + 1)


@dataclass(frozen=True)
class PathInfo:
    kind: PathKind
    link_target: str | None = None
    resolved: Path | None = None
    target_exists: bool | None = None
    error: str | None = None

    def describe(self) -> str:
        """The kind, with the link text for a symlink."""
        return f"symlink -> {self.link_target}" if self.kind == "symlink" else self.kind


def _is_reparse(st: os.stat_result) -> bool:
    return bool(getattr(st, "st_file_attributes", 0) & _REPARSE_FLAG)


def inspect_path(path: Path) -> PathInfo:
    try:
        st = os.lstat(path)
    except (FileNotFoundError, NotADirectoryError):
        return PathInfo("missing")
    except OSError as exc:
        return PathInfo("unreadable", error=f"{type(exc).__name__}: {exc.strerror or exc}")
    if stat.S_ISLNK(st.st_mode):
        try:
            raw = os.readlink(path)
        except OSError as exc:
            return PathInfo("unreadable", error=f"readlink failed: {exc.strerror or exc}")
        # realpath/exists may follow the link to read metadata; neither writes.
        return PathInfo("symlink", link_target=str(raw), resolved=Path(os.path.realpath(path)),
                        target_exists=os.path.exists(path))
    if _is_reparse(st):
        return PathInfo("reparse")
    if stat.S_ISDIR(st.st_mode):
        return PathInfo("dir")
    if stat.S_ISREG(st.st_mode):
        return PathInfo("file")
    return PathInfo("other")


def list_dir(path: Path) -> tuple[list[str], str | None]:
    """Names directly inside path (one level, no recursion). Returns (names, error)."""
    info = inspect_path(path)
    if info.kind == "missing":
        return [], None
    if info.kind != "dir":
        return [], f"not a plain directory ({info.kind})"
    try:
        return sorted(entry.name for entry in os.scandir(path)), None
    except OSError as exc:
        return [], f"{type(exc).__name__}: {exc.strerror or exc}"


def file_signature(path: Path) -> tuple:
    """('file', raw_sha256, newline_normalized_sha256), ('too-large',) or ('unreadable', reason)."""
    raw = hashlib.sha256()
    normalized = hashlib.sha256()
    size = 0
    pending_cr = False
    try:
        with open_regular(path) as handle:
            while chunk := handle.read(65536):
                raw.update(chunk)
                size += len(chunk)
                if size > MAX_HASH_BYTES:
                    return ("too-large",)
                if size <= MAX_NORMALIZED_BYTES:
                    data = (b"\r" if pending_cr else b"") + chunk
                    pending_cr = data.endswith(b"\r")
                    if pending_cr:
                        data = data[:-1]
                    normalized.update(data.replace(b"\r\n", b"\n"))
            if pending_cr and size <= MAX_NORMALIZED_BYTES:
                normalized.update(b"\r")
    except OSError as exc:
        return ("unreadable", type(exc).__name__)
    norm = normalized.hexdigest() if size <= MAX_NORMALIZED_BYTES else None
    return ("file", raw.hexdigest(), norm)


@dataclass
class TreeSignature:
    entries: dict[str, tuple] = field(default_factory=dict)
    truncated: bool = False


def _scan_names(directory: Path) -> list[str]:
    """Sorted entry names, never through a link.

    lstat said "directory", but it may have been swapped for a link since. Opening it
    O_NOFOLLOW and scanning the open handle closes that window on POSIX. Windows has no
    O_NOFOLLOW, so there the path is scanned as before.
    """
    if _NOFOLLOW and os.scandir in os.supports_fd:
        fd = os.open(directory, os.O_RDONLY | _NOFOLLOW | getattr(os, "O_DIRECTORY", 0))
        try:
            with os.scandir(fd) as it:
                return sorted(entry.name for entry in it)
        finally:
            os.close(fd)
    with os.scandir(directory) as it:
        return sorted(entry.name for entry in it)


def tree_signature(root: Path, limit: int = MAX_TREE_ENTRIES) -> TreeSignature:
    """Signature of every entry under root. Links and reparse points are recorded, not entered."""
    result = TreeSignature()
    stack: list[tuple[Path, str]] = [(root, "")]
    while stack:
        directory, prefix = stack.pop()
        try:
            names = _scan_names(directory)
        except OSError as exc:
            result.entries[prefix or "."] = ("unreadable", type(exc).__name__)
            continue
        for name in names:
            if name in IGNORED_NAMES:
                continue
            if len(result.entries) >= limit:
                result.truncated = True
                return result
            rel = f"{prefix}{name}"
            path = directory / name
            info = inspect_path(path)
            if info.kind == "symlink":
                result.entries[rel] = ("link", info.link_target)
            elif info.kind == "dir":
                result.entries[rel] = ("dir",)
                stack.append((path, rel + "/"))
            elif info.kind == "file":
                result.entries[rel] = file_signature(path)
            else:
                result.entries[rel] = (info.kind,)
    return result


@dataclass(frozen=True)
class Comparison:
    verdict: Verdict
    changed: tuple[str, ...] = ()
    only_source: tuple[str, ...] = ()
    only_installed: tuple[str, ...] = ()


def _same(a: tuple, b: tuple) -> tuple[bool, bool]:
    """(identical, identical-after-newline-normalization)."""
    if a == b:
        return True, True
    if a[0] == "file" and b[0] == "file" and a[2] is not None and a[2] == b[2]:
        return False, True
    return False, False


def compare_signatures(source: dict[str, tuple], installed: dict[str, tuple],
                       truncated: bool = False) -> Comparison:
    changed: list[str] = []
    eol_only = False
    for rel in sorted(source.keys() & installed.keys()):
        exact, normalized = _same(source[rel], installed[rel])
        if exact:
            continue
        if normalized:
            eol_only = True
        else:
            changed.append(rel)
    only_source = tuple(sorted(source.keys() - installed.keys()))
    only_installed = tuple(sorted(installed.keys() - source.keys()))
    uninspected = any(sig[0] in UNINSPECTED for sig in (*source.values(), *installed.values()))
    verdict: Verdict
    if truncated or uninspected:
        verdict = "incomplete"
    elif changed or only_source or only_installed:
        verdict = "divergent"
    elif eol_only:
        verdict = "line-endings-only"
    else:
        verdict = "identical"
    return Comparison(verdict, tuple(changed), only_source, only_installed)


def same_location(a: Path, b: Path) -> bool:
    try:
        return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))
    except (OSError, ValueError):
        return False


def is_within(path: Path, directory: Path) -> bool:
    real = Path(os.path.normcase(os.path.realpath(path)))
    base = Path(os.path.normcase(os.path.realpath(directory)))
    return real == base or base in real.parents
