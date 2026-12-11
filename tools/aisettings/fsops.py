"""Filesystem capabilities for lifecycle writes: pinned directories and exclusive publication.

Everything that changes a provider directory goes through `Dir`: an open directory
handle, so every name is resolved relative to the directory that was checked, never by
re-walking a path that may have been swapped. Publication uses a rename that refuses an
occupied name (including an empty directory or a dangling link) instead of a
check-then-rename.

Writes are enabled only where the primitives have been demonstrated (docs/adr/0013):

| Platform | Exclusive rename | Directory guard |
|---|---|---|
| macOS | `renameatx_np(RENAME_EXCL)` via ctypes | descriptor-relative, `O_NOFOLLOW` |
| Linux | `renameat2(RENAME_NOREPLACE)` via ctypes | descriptor-relative, `O_NOFOLLOW` |
| Windows | not implemented in 3A | `windows_dir_guard` exists and is tested, but nothing uses it yet |

Every write additionally probes the exclusive rename on the destination filesystem
before the destination is touched (`probe_exclusive_rename`).
"""

from __future__ import annotations

import ctypes
import errno
import os
import shutil
import stat
import sys
from contextlib import contextmanager
from pathlib import Path

POSIX = os.name == "posix"
# Platforms whose write path has passed the acceptance suite (real kill, real locks, exclusive
# rename). Every other platform stays disabled until it has: docs/adr/0013 item 7.
VALIDATED_WRITE_PLATFORMS = ("darwin", "linux")  # linux: CI run 48763656176, 2026-12-11
# Test-only seam that lets the acceptance suite run on a platform that is not validated yet,
# to collect that evidence. Not for real use.
VALIDATION_ENV = "PERSONAL_AI_SETTINGS_VALIDATE_WRITES"
_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_DIRECTORY = getattr(os, "O_DIRECTORY", 0)
_CLOEXEC = getattr(os, "O_CLOEXEC", 0)
NOFOLLOW, CLOEXEC = _NOFOLLOW, _CLOEXEC  # shared with coord
_NONBLOCK = getattr(os, "O_NONBLOCK", 0)
_REPARSE_FLAG = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
_RENAME_EXCL_DARWIN = 0x4  # <sys/stdio.h>: RENAME_EXCL
_RENAME_NOREPLACE_LINUX = 0x1  # <linux/fs.h>: RENAME_NOREPLACE

# The Windows write path (staging copy, state writes, guarded publication) is not
# implemented in 3A: everything above Dir relies on dir_fd and O_NOFOLLOW. The guard,
# the lock and reparse-point rejection exist and are tested on Windows (docs/adr/0013).


class CapabilityError(OSError):
    """A required filesystem capability is unavailable. Nothing was changed."""


class SubstitutionError(OSError):
    """A pinned directory is no longer at its expected name, or is not what was checked."""


Identity = tuple[int, int]


def identity(st: os.stat_result) -> Identity:
    return (st.st_dev, st.st_ino)


def is_reparse(st: os.stat_result) -> bool:
    return bool(getattr(st, "st_file_attributes", 0) & _REPARSE_FLAG)


def write_support_problem(platform: str | None = None) -> str | None:
    """Why lifecycle writes are disabled on this platform, or None when they may proceed."""
    platform = sys.platform if platform is None else platform
    if platform == "win32":
        return ("lifecycle writes are not implemented on Windows yet (Phase 3A covers macOS and Linux; "
                "see docs/adr/0013); preview, status and recover preview work")
    needed = {os.open, os.mkdir, os.rmdir, os.unlink, os.stat, os.symlink, os.readlink}
    if not (POSIX and needed <= os.supports_dir_fd and _NOFOLLOW and _DIRECTORY):
        return "descriptor-relative no-follow operations are unavailable on this platform"
    if _exclusive_rename_function(platform) is None:
        return f"no exclusive (no-replace) rename is available on {platform}"
    if platform not in VALIDATED_WRITE_PLATFORMS and os.environ.get(VALIDATION_ENV) != "1":
        return (f"lifecycle writes are not validated on {platform} yet (docs/adr/0013); preview, status "
                "and recover preview work")
    return None


def _exclusive_rename_function(platform: str):
    try:
        libc = ctypes.CDLL(None, use_errno=True)
    except OSError:
        return None
    name = {"darwin": "renameatx_np", "linux": "renameat2"}.get(platform)
    if name is None or not hasattr(libc, name):
        return None
    func = getattr(libc, name)
    func.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    func.restype = ctypes.c_int
    flag = _RENAME_EXCL_DARWIN if platform == "darwin" else _RENAME_NOREPLACE_LINUX
    return func, flag


class Dir:
    """An open, pinned directory (POSIX). Child names are resolved relative to it, without following links."""

    def __init__(self, fd: int, path: Path) -> None:
        self.fd = fd
        self.path = path
        self.ident = identity(os.fstat(fd))

    # --- opening -------------------------------------------------------------------

    @classmethod
    def open_trusted(cls, path: Path) -> Dir:
        """Open a directory the owner selected; links in the path itself are followed (ADR 0011)."""
        fd = os.open(path, os.O_RDONLY | _DIRECTORY | _CLOEXEC)
        if not stat.S_ISDIR(os.fstat(fd).st_mode):
            os.close(fd)
            raise NotADirectoryError(errno.ENOTDIR, "not a directory", str(path))
        return cls(fd, path)

    def open_child(self, name: str) -> Dir:
        """Open a plain child directory. A link, reparse point or anything else is refused."""
        _check_name(name)
        fd = os.open(name, os.O_RDONLY | _DIRECTORY | _NOFOLLOW | _CLOEXEC, dir_fd=self.fd)
        st = os.fstat(fd)
        if not stat.S_ISDIR(st.st_mode) or is_reparse(st):
            os.close(fd)
            raise SubstitutionError(errno.ENOTDIR, "not a plain directory", str(self.path / name))
        return Dir(fd, self.path / name)

    def close(self) -> None:
        if self.fd >= 0:
            os.close(self.fd)
            self.fd = -1

    def __enter__(self) -> Dir:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # --- inspection ----------------------------------------------------------------

    def lstat(self, name: str) -> os.stat_result | None:
        _check_name(name)
        try:
            return os.stat(name, dir_fd=self.fd, follow_symlinks=False)
        except FileNotFoundError:
            return None

    def readlink(self, name: str) -> str:
        _check_name(name)
        return os.readlink(name, dir_fd=self.fd)

    def names(self) -> list[str]:
        with os.scandir(self.fd) as it:
            return sorted(entry.name for entry in it)

    def still_at(self, parent: Dir, name: str) -> bool:
        """True when `parent/name` is still this very directory (not a link, not a replacement)."""
        st = parent.lstat(name)
        return st is not None and stat.S_ISDIR(st.st_mode) and identity(st) == self.ident

    # --- changes -------------------------------------------------------------------

    def mkdir(self, name: str, mode: int = 0o755) -> None:
        _check_name(name)
        os.mkdir(name, mode, dir_fd=self.fd)

    def symlink(self, target: str, name: str, is_dir: bool) -> None:
        _check_name(name)
        os.symlink(target, name, target_is_directory=is_dir, dir_fd=self.fd)

    def replace_file(self, name: str, body: bytes) -> None:
        """Atomically replace `name` here: write a temporary file, flush it, rename, flush the directory.

        Callers hold the profile lock, so the fixed temporary name cannot collide.
        """
        temp = name + ".tmp"
        self.remove_tree(temp)
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOFOLLOW | _CLOEXEC, 0o600, dir_fd=self.fd)
        try:
            view = memoryview(body)
            while view:
                view = view[os.write(fd, view):]
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(temp, name, src_dir_fd=self.fd, dst_dir_fd=self.fd)
        self.fsync()

    def remove_tree(self, name: str) -> None:
        """Delete `name` here without following links. Used only in tool-owned directories (state, and the
        temporary file of an atomic replacement in the coordination directory)."""
        _check_name(name)
        st = self.lstat(name)
        if st is None:
            return
        if stat.S_ISDIR(st.st_mode):
            if not shutil.rmtree.avoids_symlink_attacks:
                raise CapabilityError(errno.ENOTSUP, "no symlink-safe recursive delete on this platform")
            shutil.rmtree(name, dir_fd=self.fd)
        else:
            os.unlink(name, dir_fd=self.fd)

    def fsync(self) -> None:
        fsync_fd(self.fd)


def fsync_fd(fd: int) -> None:
    try:
        os.fsync(fd)
    except OSError as exc:
        # Some filesystems refuse fsync on a directory; the data itself was flushed.
        if exc.errno not in (errno.EINVAL, errno.ENOTSUP, errno.EBADF):
            raise


def _check_name(name: str) -> None:
    if not name or name in (".", "..") or "/" in name or "\\" in name or "\0" in name:
        raise ValueError(f"unsafe path component: {name!r}")


def exclusive_rename(src: Dir, src_name: str, dst: Dir, dst_name: str) -> None:
    """Move src/src_name to dst/dst_name only if nothing at all exists at the destination name.

    Raises FileExistsError when the name is occupied, CapabilityError when the platform
    cannot do a no-replace rename. There is no fallback to a check-then-rename.
    """
    _check_name(src_name)
    _check_name(dst_name)
    problem = write_support_problem()
    if problem:
        raise CapabilityError(errno.ENOTSUP, problem)
    func, flag = _exclusive_rename_function(sys.platform)
    ctypes.set_errno(0)
    result = func(src.fd, os.fsencode(src_name), dst.fd, os.fsencode(dst_name), flag)
    if result == 0:
        return
    err = ctypes.get_errno()
    if err == errno.EEXIST or err == errno.ENOTEMPTY:
        raise FileExistsError(err, "destination is occupied", str(dst.path / dst_name))
    if err in (errno.ENOSYS, errno.EINVAL, errno.ENOTSUP, getattr(errno, "EOPNOTSUPP", errno.ENOTSUP)):
        raise CapabilityError(err, "exclusive rename unsupported on this filesystem", str(dst.path))
    raise OSError(err, os.strerror(err), str(src.path / src_name))


def probe_exclusive_rename(work: Dir) -> None:
    """Prove, on this filesystem, that the rename refuses an occupied directory and a dangling link.

    Runs inside a scratch directory in the state area, never in a provider directory.
    Raises CapabilityError when the primitive does not behave as required.
    """
    name = ".probe"
    work.remove_tree(name)
    work.mkdir(name, 0o700)
    try:
        with work.open_child(name) as probe:
            probe.mkdir("a", 0o700)
            probe.mkdir("occupied", 0o700)
            probe.symlink("missing-target", "dangling", True)
            for occupied in ("occupied", "dangling"):
                try:
                    exclusive_rename(probe, "a", probe, occupied)
                except FileExistsError:
                    continue
                raise CapabilityError(errno.ENOTSUP, f"rename replaced an existing {occupied} entry")
            exclusive_rename(probe, "a", probe, "vacant")
            if probe.lstat("vacant") is None or probe.lstat("a") is not None:
                raise CapabilityError(errno.ENOTSUP, "exclusive rename did not move the entry")
    finally:
        work.remove_tree(name)


def symlink_problem(work: Dir) -> str | None:
    """Can this process create a symlink here? Probed in the state area, never in a provider directory."""
    name = ".probe-link"
    try:
        work.remove_tree(name)
        work.symlink("probe-target", name, True)
    except (OSError, NotImplementedError) as exc:
        return f"symlink creation unavailable: {exc.strerror or exc}"
    finally:
        try:
            work.remove_tree(name)
        except OSError:
            pass
    return None


# --- Windows directory guard -----------------------------------------------------------

_FILE_LIST_DIRECTORY = 0x0001
_FILE_READ_ATTRIBUTES = 0x0080
_FILE_SHARE_READ = 0x1
_FILE_SHARE_WRITE = 0x2
_OPEN_EXISTING = 3
_FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
_FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000


@contextmanager
def windows_dir_guard(path: Path):
    """Hold `path` open without delete sharing, so it cannot be renamed, removed or replaced.

    The handle is opened on the entry itself (not a reparse target) and refused if the
    entry is a reparse point or not a directory. Windows only.
    """
    if sys.platform != "win32":
        raise CapabilityError(errno.ENOTSUP, "the directory-handle guard is Windows-only")
    from ctypes import wintypes  # noqa: PLC0415  (Windows-only module contents)

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel32.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    close = kernel32.CloseHandle
    close.argtypes = [wintypes.HANDLE]
    handle = create(str(path), _FILE_LIST_DIRECTORY | _FILE_READ_ATTRIBUTES,
                    _FILE_SHARE_READ | _FILE_SHARE_WRITE, None, _OPEN_EXISTING,
                    _FILE_FLAG_BACKUP_SEMANTICS | _FILE_FLAG_OPEN_REPARSE_POINT, None)
    if handle in (None, wintypes.HANDLE(-1).value):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        st = os.lstat(path)
        if is_reparse(st) or not stat.S_ISDIR(st.st_mode):
            raise SubstitutionError(errno.ENOTDIR, "not a plain directory", str(path))
        yield identity(st)
    finally:
        close(handle)
