"""Profile coordination: canonical profile identity, its state binding and the writer lock.

A provider profile is one Claude configuration root, identified by the filesystem
identity (device, inode) of that directory, so a symlinked, case-variant or otherwise
aliased spelling of the same root maps to the same profile. For each profile the
per-user coordination directory holds:

    <coordination>/<profile>.lock   kernel-held writer lock; the file is never deleted
    <coordination>/<profile>.json   binding: canonical root, state directory, native directory

The binding pins one state directory per profile, so a second checkout or a different
--state-dir cannot write receipts elsewhere or hide a pending transaction. Read-only
commands only read the binding; they never create the directory, the lock or the file.
"""

from __future__ import annotations

import errno
import hashlib
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path

from . import fsinspect, fsops
from .config import Paths, overlap_problem

BINDING_SCHEMA = "personal-ai-settings/profile-binding"
BINDING_VERSION = 1
MAX_BINDING_BYTES = 64 * 1024
_NOFOLLOW, _CLOEXEC = fsops.NOFOLLOW, fsops.CLOEXEC


class CoordinationError(Exception):
    """The profile cannot be coordinated safely; no write may proceed."""


class LockBusy(CoordinationError):
    """Another process holds the writer lock for this profile."""


@dataclass(frozen=True)
class Profile:
    key: str
    root: Path  # canonical (realpath) Claude configuration root
    ident: tuple[int, int]


def real(path: Path) -> Path:
    return Path(os.path.realpath(path))


def profile_for(claude_root: Path) -> Profile | None:
    """The profile of an existing configuration root, or None when the root does not exist."""
    canonical = real(claude_root)
    try:
        st = os.stat(canonical)
    except (FileNotFoundError, NotADirectoryError):
        return None
    if not os.path.isdir(canonical):
        return None
    ident = (st.st_dev, st.st_ino)
    key = hashlib.sha256(f"{ident[0]}:{ident[1]}".encode()).hexdigest()[:32]
    return Profile(key, canonical, ident)


@dataclass(frozen=True)
class Binding:
    profile: str
    claude_root: str
    state_dir: str
    native_dir: str


def _coordination(paths: Paths) -> Path:
    if paths.coordination is None:
        raise CoordinationError(paths.coordination_error or "coordination directory unknown")
    return paths.coordination


def binding_path(paths: Paths, profile: Profile) -> Path:
    return _coordination(paths) / f"{profile.key}.json"


def lock_path(paths: Paths, profile: Profile) -> Path:
    return _coordination(paths) / f"{profile.key}.lock"


def read_binding(paths: Paths, profile: Profile) -> Binding | None:
    """The recorded binding, None when absent. Raises CoordinationError when it cannot be trusted."""
    path = binding_path(paths, profile)
    info = fsinspect.inspect_path(path)
    if info.kind == "missing":
        return None
    if info.kind != "file":
        raise CoordinationError(f"profile binding {path} is not a regular file ({info.kind})")
    try:
        raw = fsinspect.read_prefix(path, MAX_BINDING_BYTES)
        data = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise CoordinationError(f"profile binding {path} is unreadable or malformed: {exc}") from None
    fields = ("profile", "claude_root", "state_dir", "native_dir")
    if (not isinstance(data, dict) or data.get("schema") != BINDING_SCHEMA
            or type(data.get("version")) is not int or data["version"] != BINDING_VERSION
            or not all(isinstance(data.get(f), str) and data.get(f) for f in fields)
            or data["profile"] != profile.key):
        raise CoordinationError(f"profile binding {path} has an unsupported or unexpected format")
    binding = Binding(*(data[f] for f in fields))
    problem = _bound_paths_problem(binding, paths)
    if problem:
        raise CoordinationError(f"profile binding {path} cannot be trusted: {problem}")
    if not _same_root(Path(binding.claude_root), profile):
        raise CoordinationError(
            f"profile binding {path} names {binding.claude_root}, which is no longer the configuration "
            f"root {profile.root} (was the root replaced?)")
    return binding


def _bound_paths_problem(binding: Binding, paths: Paths) -> str | None:
    """The recorded directories are data: they must be plain absolute paths and stay clear of the
    provider directories, or status and rebind would read (and writers trust) whatever they name."""
    for label, raw in (("state_dir", binding.state_dir), ("native_dir", binding.native_dir)):
        if not os.path.isabs(raw) or os.path.normpath(raw) != raw or "\0" in raw:
            return f"{label} {raw!r} is not a normalized absolute path"
    # The same rule state_dir_problem and native_dir_problem apply when the binding is written.
    roots = (Path(binding.claude_root), paths.claude)
    return (overlap_problem(Path(binding.state_dir), "state_dir", (*roots, paths.agents, Path(binding.native_dir)))
            or overlap_problem(Path(binding.native_dir), "native_dir", roots))


def _same_root(recorded: Path, profile: Profile) -> bool:
    if recorded == profile.root:
        return True
    try:
        st = os.stat(recorded)
    except OSError:
        return False
    return (st.st_dev, st.st_ino) == profile.ident


def bound_state_dir(paths: Paths, profile: Profile) -> tuple[Path, str | None]:
    """The state directory to read for this profile, and a mismatch message if --state-dir differs.

    Read-only. A binding wins over the given state directory so a pending transaction
    or receipt cannot be hidden by pointing at another directory.
    """
    binding = read_binding(paths, profile)
    if binding is None:
        return paths.state, None
    bound = Path(binding.state_dir)
    if real(paths.state) != real(bound):
        return bound, f"profile is bound to state directory {bound}, not {paths.state}"
    return bound, None


def native_dir(paths: Paths) -> str:
    """Recorded resolved, like the state directory, so aliases of one native directory agree."""
    return str(real(paths.agents))


def binding_problem(paths: Paths, current: Binding | None) -> str | None:
    """Why these options disagree with the recorded binding, or None (also when nothing is bound)."""
    if current is None:
        return None
    if real(Path(current.state_dir)) != real(paths.state):
        return (f"profile is bound to state directory {current.state_dir}; use --state-dir "
                f"{current.state_dir}, or move the binding with `manage.py rebind` (preview first)")
    if real(Path(current.native_dir)) != real(paths.agents):
        return (f"profile is bound to native directory {current.native_dir}; use --agents-dir "
                f"{current.native_dir}, or move the binding with `manage.py rebind` (preview first)")
    return None


def ensure_binding(paths: Paths, profile: Profile) -> Binding:
    """Return the binding, creating it on first use. Call only while holding the profile lock."""
    current = read_binding(paths, profile)
    problem = binding_problem(paths, current)
    if problem:
        raise CoordinationError(problem)
    return current if current is not None else write_binding(paths, profile)


def write_binding(paths: Paths, profile: Profile) -> Binding:
    """Record (or replace) the binding to the given state and native directories.

    Call only while holding the profile lock, after checking that replacing it cannot hide
    a pending transaction or receipts (see lifecycle.rebind).
    """
    binding = Binding(profile.key, str(profile.root), str(real(paths.state)), native_dir(paths))
    body = json.dumps({"schema": BINDING_SCHEMA, "version": BINDING_VERSION, **binding.__dict__},
                      indent=2, ensure_ascii=False).encode("utf-8")
    with fsops.Dir.open_trusted(_coordination(paths)) as where:
        where.replace_file(binding_path(paths, profile).name, body)
    return binding


def prepare_coordination_dir(paths: Paths) -> None:
    """Create the coordination directory (owner-only) if needed; it must be a plain directory."""
    where = _coordination(paths)
    os.makedirs(where, mode=0o700, exist_ok=True)
    if fsinspect.inspect_path(where).kind != "dir":
        raise CoordinationError(f"coordination directory {where} is not a plain directory")


class _KernelLock:
    """Non-blocking, kernel-held exclusive lock on an open descriptor. Released by the OS when the
    process exits; ownership is never inferred from a PID or file content."""

    busy_message = "another process holds the writer lock"

    def __init__(self) -> None:
        self.fd = -1

    def _open(self) -> int:
        raise NotImplementedError

    def _check(self, fd: int) -> None:
        """Verify the opened object before locking it; raise to refuse."""

    def acquire(self) -> None:
        fd = self._open()
        try:
            self._check(fd)
            _lock_nonblocking(fd)
        except BlockingIOError:
            os.close(fd)
            raise LockBusy(self.busy_message) from None
        except BaseException:
            os.close(fd)
            raise
        self.fd = fd

    def release(self) -> None:
        if self.fd >= 0:
            os.close(self.fd)  # closing the descriptor releases the lock
            self.fd = -1

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *exc) -> None:
        self.release()


class ProfileLock(_KernelLock):
    """The per-profile lock file in the coordination directory.

    The lock file stays in place: deleting it while another process holds it would let a
    third process lock a different file of the same name.
    """

    def __init__(self, path: Path) -> None:
        super().__init__()
        self.path = path
        self.busy_message = f"another process holds the writer lock {path}"

    def _open(self) -> int:
        return os.open(self.path, os.O_RDWR | os.O_CREAT | _NOFOLLOW | _CLOEXEC, 0o600)


class RootLock(_KernelLock):
    """Non-blocking kernel lock on the configuration root directory itself (POSIX).

    Every writer of a profile opens the same directory, whatever $HOME or coordination
    directory it uses, so two writers can never both proceed. The directory is opened
    read-only and nothing is written into it; the lock lives on the open descriptor and
    the kernel drops it when the process exits.
    """

    def __init__(self, profile: Profile) -> None:
        super().__init__()
        self.profile = profile
        self.busy_message = (f"another process holds the writer lock on configuration root {profile.root} "
                             "(it may use a different HOME or coordination directory)")

    def _open(self) -> int:
        return os.open(self.profile.root, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | _CLOEXEC)

    def _check(self, fd: int) -> None:
        st = os.fstat(fd)
        if (st.st_dev, st.st_ino) != self.profile.ident:
            raise CoordinationError(f"configuration root {self.profile.root} changed while it was locked")


def _lock_nonblocking(fd: int) -> None:
    if sys.platform == "win32":
        import msvcrt  # noqa: PLC0415

        os.lseek(fd, 0, os.SEEK_SET)
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EDEADLK):
                raise BlockingIOError(exc.errno, "locked") from None
            raise
        return
    import fcntl  # noqa: PLC0415

    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
