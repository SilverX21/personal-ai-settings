"""The per-profile state document: receipts and at most one pending transaction.

    <state>/profiles/<profile>/state.json   versioned document, replaced atomically
    <state>/profiles/<profile>/staging/     staged objects of the pending transaction

Every field is validated on read and anything unexpected fails closed (StateError): a
corrupt or unsupported document must never authorize a write. Destinations are derived
from the component key and compared, never taken from the document as a path. Receipts
are the only authority for ownership; identities and fingerprints in them are checks
against what is on disk, not proof on their own.
"""

from __future__ import annotations

import json
import os
import re
import stat
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from . import fsinspect, fsops

SCHEMA = "personal-ai-settings/state"
VERSION = 1
MAX_STATE_BYTES = 16 * 1024 * 1024
STATE_FILE = "state.json"
STAGING = "staging"
STAGED_OBJECT = "object"
KINDS = {"skill": "skills", "agent": "agents"}
MODES = ("copy", "symlink")
# staging: nothing published · intent: identities recorded, publication may have happened ·
# rolling-back: recovery is moving the published object back to staging · removing: the
# staged object was verified as ours and is being deleted · committed: receipt written.
PHASES = ("staging", "intent", "rolling-back", "removing", "committed")
OBJECT_TYPES = ("dir", "file", "symlink")
_SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
_OPERATION = re.compile(r"[0-9a-f]{32}")
_FINGERPRINT = re.compile(r"sha256:[0-9a-f]{64}")
_PROFILE = re.compile(r"[0-9a-f]{32}")


class StateError(Exception):
    """The state document is missing pieces, corrupt or of an unsupported version."""


def name_problem(kind: str, name: str) -> str | None:
    """Why `name` cannot be a component ID, or None. Conservative: no aliases are possible."""
    if kind not in KINDS:
        return f"unknown component kind {kind!r}"
    if unicodedata.normalize("NFC", name) != name or not _SAFE_NAME.fullmatch(name) or name.endswith("."):
        return f"unsupported component name {name!r} (letters, digits, '.', '_' and '-' only)"
    if kind == "agent" and not name.endswith(".md"):
        return f"agent name must be a .md file name: {name!r}"
    return None


def component_key(kind: str, name: str) -> str:
    return f"{kind}:{name}"


def destination(kind: str, name: str) -> str:
    """The install location relative to the configuration root, derived from the key only."""
    return f"{KINDS[kind]}/{name}"


def alias_of(a: str, b: str) -> bool:
    """Different names that a case-insensitive or normalizing filesystem may treat as one."""
    fold = lambda s: unicodedata.normalize("NFC", s).casefold()  # noqa: E731
    return a != b and fold(a) == fold(b)


@dataclass
class StateDoc:
    profile: str
    receipts: dict[str, dict] = field(default_factory=dict)
    pending: dict | None = None

    def to_json(self) -> bytes:
        body = {"schema": SCHEMA, "version": VERSION, "profile": self.profile,
                "receipts": self.receipts, "pending": self.pending}
        return json.dumps(body, indent=2, sort_keys=True, ensure_ascii=False).encode("utf-8")


def profile_dir(state_root: Path, profile_key: str) -> Path:
    return state_root / "profiles" / profile_key


# --- validation -------------------------------------------------------------------------


def _need(cond: bool, what: str) -> None:
    if not cond:
        raise StateError(what)


def _int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _check_object(obj, where: str) -> None:
    _need(isinstance(obj, dict) and set(obj) == {"type", "dev", "ino"}, f"{where}: object identity malformed")
    _need(obj["type"] in OBJECT_TYPES and _int(obj["dev"]) and _int(obj["ino"]), f"{where}: object identity malformed")


def _check_component(entry: dict, where: str) -> None:
    kind, name = entry.get("kind"), entry.get("id")
    _need(isinstance(kind, str) and isinstance(name, str), f"{where}: kind and id must be strings")
    problem = name_problem(kind, name)
    _need(problem is None, f"{where}: {problem}")
    _need(entry.get("destination") == destination(kind, name),
          f"{where}: destination does not match the one derived from {kind} {name}")
    mode = entry.get("mode")
    _need(mode in MODES, f"{where}: unknown mode {mode!r}")
    link, fp, src_fp = entry.get("link_target"), entry.get("fingerprint"), entry.get("source_fingerprint")
    _need(isinstance(src_fp, str) and bool(_FINGERPRINT.fullmatch(src_fp)), f"{where}: source fingerprint malformed")
    if mode == "copy":
        _need(isinstance(fp, str) and bool(_FINGERPRINT.fullmatch(fp)) and link is None,
              f"{where}: copy needs a fingerprint and no link target")
    else:
        _need(fp is None and isinstance(link, str) and link and "\0" not in link,
              f"{where}: symlink needs a link target and no copy fingerprint")


RECEIPT_FIELDS = {"profile", "kind", "id", "destination", "mode", "object", "fingerprint", "link_target",
                  "source_fingerprint", "provenance"}
PENDING_FIELDS = {"operation", "action", "phase", "kind", "id", "destination", "mode", "object",
                  "fingerprint", "link_target", "source_fingerprint", "parent", "source", "started_at"}


def validate_receipt(key: str, receipt, profile_key: str) -> None:
    where = f"receipt {key!r}"
    _need(isinstance(receipt, dict) and set(receipt) == RECEIPT_FIELDS, f"{where}: unexpected fields")
    bound = receipt["profile"]
    _need(isinstance(bound, dict) and set(bound) == {"key", "root"} and isinstance(bound["root"], str)
          and bool(bound["root"]) and isinstance(bound["key"], str) and bool(_PROFILE.fullmatch(bound["key"])),
          f"{where}: bound profile malformed")
    # A receipt copied in from another profile's state must never authorize anything here.
    _need(bound["key"] == profile_key,
          f"{where}: recorded for profile {bound['key']} ({bound['root']}), not {profile_key}")
    _check_component(receipt, where)
    _need(key == component_key(receipt["kind"], receipt["id"]), f"{where}: key does not match kind and id")
    _check_object(receipt["object"], where)
    expected_type = "symlink" if receipt["mode"] == "symlink" else ("dir" if receipt["kind"] == "skill" else "file")
    _need(receipt["object"]["type"] == expected_type, f"{where}: object type does not match mode and kind")
    prov = receipt["provenance"]
    _need(isinstance(prov, dict) and isinstance(prov.get("operation"), str)
          and bool(_OPERATION.fullmatch(prov["operation"])) and prov.get("action") == "install"
          and isinstance(prov.get("source"), str) and isinstance(prov.get("repo"), str)
          and isinstance(prov.get("committed_at"), str), f"{where}: provenance malformed")


def check_pending(pending) -> None:
    where = "pending transaction"
    _need(isinstance(pending, dict) and set(pending) == PENDING_FIELDS, f"{where}: unexpected fields")
    _need(isinstance(pending["operation"], str) and bool(_OPERATION.fullmatch(pending["operation"])),
          f"{where}: operation ID malformed")
    _need(pending["action"] == "install", f"{where}: unsupported action {pending['action']!r}")
    _need(pending["phase"] in PHASES, f"{where}: unknown phase {pending['phase']!r}")
    _check_component(pending, where)
    _need(isinstance(pending["source"], str) and isinstance(pending["started_at"], str), f"{where}: malformed")
    if pending["phase"] == "staging":
        _need(pending["object"] is None and pending["parent"] is None, f"{where}: staging carries no identities")
        return
    _check_object(pending["object"], where)
    parent = pending["parent"]
    _need(isinstance(parent, dict) and set(parent) == {"created", "dev", "ino"}
          and isinstance(parent["created"], bool) and _int(parent["dev"]) and _int(parent["ino"]),
          f"{where}: install directory identity malformed")


def parse(raw: bytes, profile_key: str) -> StateDoc:
    try:
        data = json.loads(raw.decode("utf-8"))
    except UnicodeDecodeError as exc:
        raise StateError(f"state document is not UTF-8 (byte {exc.start})") from None
    except RecursionError:
        raise StateError("state document nested too deeply") from None
    except ValueError as exc:
        raise StateError(f"state document is not valid JSON: {str(exc).split(';')[0]}") from None
    _need(isinstance(data, dict) and set(data) == {"schema", "version", "profile", "receipts", "pending"},
          "state document has unexpected top-level fields")
    _need(data["schema"] == SCHEMA, f"state document schema {data['schema']!r} is not {SCHEMA!r}")
    _need(type(data["version"]) is int and data["version"] == VERSION, f"state document version {data['version']!r} is not supported "
          f"(this tool reads version {VERSION})")
    _need(isinstance(data["profile"], str) and bool(_PROFILE.fullmatch(data["profile"])),
          "state document profile malformed")
    _need(data["profile"] == profile_key, "state document belongs to a different profile")
    receipts = data["receipts"]
    _need(isinstance(receipts, dict), "receipts must be an object")
    for key, receipt in receipts.items():
        validate_receipt(key, receipt, profile_key)
    if data["pending"] is not None:
        check_pending(data["pending"])
    return StateDoc(data["profile"], receipts, data["pending"])


# --- reading and writing ------------------------------------------------------------------


@dataclass(frozen=True)
class Snapshot:
    doc: StateDoc
    changing: bool = False


def read_snapshot(pdir: Path, profile_key: str) -> Snapshot:
    """Read-only. Missing state is an empty document; a file replaced mid-read is 'changing'."""
    path = pdir / STATE_FILE
    info = fsinspect.inspect_path(path)
    if info.kind == "missing":
        return Snapshot(StateDoc(profile_key))
    if info.kind != "file":
        raise StateError(f"state document {path} is not a regular file ({info.kind})")
    try:
        before = os.lstat(path)
        raw = fsinspect.read_prefix(path, MAX_STATE_BYTES)
        after = os.lstat(path)
    except OSError as exc:
        raise StateError(f"state document {path} is unreadable: {exc.strerror or exc}") from None
    if len(raw) > MAX_STATE_BYTES:
        raise StateError(f"state document {path} is too large")
    changing = (before.st_ino, before.st_mtime_ns, before.st_size) != (after.st_ino, after.st_mtime_ns, after.st_size)
    return Snapshot(parse(raw, profile_key), changing=changing)


def write(pdir: fsops.Dir, doc: StateDoc) -> None:
    """Atomically replace state.json (callers hold the profile lock)."""
    pdir.replace_file(STATE_FILE, doc.to_json())


def read_locked(pdir: fsops.Dir, profile_key: str) -> StateDoc:
    """Read the document through the pinned profile directory (writers, under the lock)."""
    try:
        fd = os.open(STATE_FILE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=pdir.fd)
    except FileNotFoundError:
        return StateDoc(profile_key)
    except OSError as exc:
        raise StateError(f"state document unreadable: {exc.strerror or exc}") from None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise StateError("state document is not a regular file")
        chunks, size = [], 0
        while chunk := os.read(fd, 1024 * 1024):
            size += len(chunk)
            if size > MAX_STATE_BYTES:
                raise StateError("state document is too large")
            chunks.append(chunk)
    finally:
        os.close(fd)
    return parse(b"".join(chunks), profile_key)
