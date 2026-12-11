"""Strict content inventory used to authorize lifecycle writes, and the matching staged copy.

Unlike the diagnostic comparison in fsinspect (which skips Finder noise, normalizes line
endings and tolerates truncation), this inventory is complete or it fails: every entry
is listed, every file's raw bytes are hashed, and anything it cannot vouch for (a link,
reparse point, hard-linked file, special file, unreadable or oversized entry, or an
entry that changes while it is read) raises InventoryError. The same function checks
the source, the staged copy and the installed copy, so "equal fingerprints" always
means "equal by the same rules".
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
from dataclasses import dataclass
from pathlib import Path

from . import fsops

MAX_ENTRIES = 20_000
MAX_FILE_BYTES = 64 * 1024 * 1024
_CHUNK = 1024 * 1024
_BINARY = getattr(os, "O_BINARY", 0)


class InventoryError(OSError):
    """The object cannot be inventoried completely; it must not authorize a write."""


@dataclass(frozen=True)
class Inventory:
    """Entries: (relative path, "dir") or (relative path, "file", raw SHA-256, owner-executable)."""
    entries: tuple[tuple, ...]

    @property
    def kind(self) -> str:
        return self.entries[0][1]

    @property
    def fingerprint(self) -> str:
        # ensure_ascii keeps undecodable POSIX names (surrogate escapes) deterministic.
        blob = json.dumps([list(e) for e in self.entries], separators=(",", ":"), ensure_ascii=True)
        return "sha256:" + hashlib.sha256(blob.encode("ascii")).hexdigest()


def _join(rel: str, name: str) -> str:
    return name if rel == "." else f"{rel}/{name}"


def _executable(st: os.stat_result) -> bool:
    # Windows has no executable bit; recording False keeps fingerprints comparable there.
    return fsops.POSIX and bool(st.st_mode & stat.S_IXUSR)


def _hash_open_file(fd: int, expected: os.stat_result, where: str) -> str:
    st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode) or fsops.identity(st) != fsops.identity(expected):
        raise InventoryError(0, "file changed while it was opened", where)
    if st.st_nlink > 1:
        raise InventoryError(0, "hard-linked file (shared with another path)", where)
    digest, size = hashlib.sha256(), 0
    while chunk := os.read(fd, _CHUNK):
        size += len(chunk)
        if size > MAX_FILE_BYTES:
            raise InventoryError(0, "file too large to verify", where)
        digest.update(chunk)
    # A write while hashing leaves a digest of neither version: refuse it. Size, mtime and (POSIX)
    # ctime are compared before and after; ctime also moves on chmod and on writes that keep mtime.
    # An edit inside one timestamp tick that keeps the size cannot be seen; staging re-verifies.
    after = os.fstat(fd)
    if size != st.st_size or _change_stamp(after) != _change_stamp(st):
        raise InventoryError(0, "file changed while it was being read", where)
    return digest.hexdigest()


def _change_stamp(st: os.stat_result) -> tuple[int, ...]:
    """(size, mtime_ns[, ctime_ns]): what moves when a file is written or its mode changes.
    Windows reports creation time as st_ctime, which a write does not move, so it is left out."""
    return (st.st_size, st.st_mtime_ns) + ((st.st_ctime_ns,) if fsops.POSIX else ())


class _Walk:
    def __init__(self, where: Path) -> None:
        self.where = where
        self.entries: list[tuple] = []

    def add(self, entry: tuple) -> None:
        if len(self.entries) >= MAX_ENTRIES:
            raise InventoryError(0, f"more than {MAX_ENTRIES} entries", str(self.where))
        self.entries.append(entry)

    def refuse(self, st: os.stat_result | None, rel: str) -> None:
        if st is None:
            raise InventoryError(0, "entry vanished during inventory", f"{self.where}:{rel}")
        if stat.S_ISLNK(st.st_mode):
            raise InventoryError(0, "symbolic link inside a component (not supported)", f"{self.where}:{rel}")
        if fsops.is_reparse(st):
            raise InventoryError(0, "reparse point (junction or similar) inside a component", f"{self.where}:{rel}")
        raise InventoryError(0, "special file (not a regular file or directory)", f"{self.where}:{rel}")

    # POSIX: descriptor-relative, never following links.
    def posix(self, parent_fd: int, name: str, rel: str) -> None:
        try:
            st = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
        except FileNotFoundError:
            st = None
        where = f"{self.where}:{rel}"
        if st is not None and stat.S_ISDIR(st.st_mode):
            fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent_fd)
            try:
                if fsops.identity(os.fstat(fd)) != fsops.identity(st):
                    raise InventoryError(0, "directory changed while it was opened", where)
                self.add((rel, "dir"))
                with os.scandir(fd) as it:
                    names = sorted(entry.name for entry in it)
                for child in names:
                    self.posix(fd, child, _join(rel, child))
            finally:
                os.close(fd)
        elif st is not None and stat.S_ISREG(st.st_mode):
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent_fd)
            try:
                self.add((rel, "file", _hash_open_file(fd, st, where), _executable(st)))
            finally:
                os.close(fd)
        else:
            self.refuse(st, rel)

    # Windows: no descriptor-relative calls; reparse points are refused before use.
    def by_path(self, path: Path, rel: str) -> None:
        try:
            st = os.lstat(path)
        except FileNotFoundError:
            st = None
        if st is not None and fsops.is_reparse(st):
            self.refuse(st, rel)
        if st is not None and stat.S_ISDIR(st.st_mode):
            self.add((rel, "dir"))
            with os.scandir(path) as it:
                names = sorted(entry.name for entry in it)
            for child in names:
                self.by_path(path / child, _join(rel, child))
        elif st is not None and stat.S_ISREG(st.st_mode):
            fd = os.open(path, os.O_RDONLY | _BINARY)
            try:
                self.add((rel, "file", _hash_open_file(fd, st, f"{self.where}:{rel}"), _executable(st)))
            finally:
                os.close(fd)
        else:
            self.refuse(st, rel)


def _finish(walk: _Walk) -> Inventory:
    return Inventory(tuple(walk.entries))


def inventory_in(parent: fsops.Dir, name: str) -> Inventory:
    """Inventory `name` inside a pinned directory (POSIX)."""
    walk = _Walk(parent.path / name)
    try:
        walk.posix(parent.fd, name, ".")
    except RecursionError:
        raise InventoryError(0, "nested too deeply", str(walk.where)) from None
    except InventoryError:
        raise
    except OSError as exc:
        raise InventoryError(exc.errno or 0, f"unreadable: {exc.strerror or exc}", str(walk.where)) from None
    return _finish(walk)


def inventory_path(path: Path) -> Inventory:
    """Inventory the object at `path` without following a link at `path` or below it.

    The parent of `path` is opened as given (it is a trusted or already checked location).
    """
    if not fsops.POSIX:
        walk = _Walk(path)
        try:
            walk.by_path(path, ".")
        except RecursionError:
            raise InventoryError(0, "nested too deeply", str(path)) from None
        except InventoryError:
            raise
        except OSError as exc:
            raise InventoryError(exc.errno or 0, f"unreadable: {exc.strerror or exc}", str(path)) from None
        return _finish(walk)
    try:
        parent = fsops.Dir.open_trusted(path.parent)
    except OSError as exc:
        raise InventoryError(exc.errno or 0, f"unreadable: {exc.strerror or exc}", str(path)) from None
    with parent:
        return inventory_in(parent, path.name)


def copy_into(source: Path, dest: fsops.Dir, name: str) -> None:
    """Copy the object at `source` to dest/name: real directories and regular files only.

    Creates every entry exclusively (an existing name fails), flushes each file and
    directory, and sets file modes to 0644 or 0755 (directories 0755) so the result
    does not depend on umask. POSIX only; the caller checks write support first.
    """
    with fsops.Dir.open_trusted(source.parent) as src_parent:
        _copy(src_parent.fd, source.name, dest.fd, name, str(source))


def _copy(src_fd: int, src_name: str, dst_fd: int, dst_name: str, where: str) -> None:
    st = os.stat(src_name, dir_fd=src_fd, follow_symlinks=False)
    if stat.S_ISDIR(st.st_mode):
        os.mkdir(dst_name, 0o700, dir_fd=dst_fd)
        sfd = os.open(src_name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=src_fd)
        try:
            dfd = os.open(dst_name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=dst_fd)
            try:
                with os.scandir(sfd) as it:
                    names = sorted(entry.name for entry in it)
                for child in names:
                    _copy(sfd, child, dfd, child, f"{where}/{child}")
                os.fchmod(dfd, 0o755)
                fsops.fsync_fd(dfd)
            finally:
                os.close(dfd)
        finally:
            os.close(sfd)
    elif stat.S_ISREG(st.st_mode):
        sfd = os.open(src_name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=src_fd)
        try:
            if not stat.S_ISREG(os.fstat(sfd).st_mode):
                raise InventoryError(0, "file changed while it was opened", where)
            dfd = os.open(dst_name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=dst_fd)
            try:
                while chunk := os.read(sfd, _CHUNK):
                    view = memoryview(chunk)
                    while view:
                        view = view[os.write(dfd, view):]
                os.fchmod(dfd, 0o755 if st.st_mode & stat.S_IXUSR else 0o644)
                os.fsync(dfd)
            finally:
                os.close(dfd)
        finally:
            os.close(sfd)
    else:
        raise InventoryError(0, "not a regular file or directory", where)
