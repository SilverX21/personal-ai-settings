"""Read-only view of lifecycle ownership: which state applies, and whether receipts still hold.

Used by `status` and by install/recover previews. Nothing here creates a file, a
directory or a lock.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from . import coord, fsinspect, inventory, state
from .config import Paths


@dataclass(frozen=True)
class StateView:
    profile: coord.Profile | None
    state_dir: Path
    snapshot: state.Snapshot | None
    problems: tuple[str, ...] = ()  # fail-closed reasons: corrupt state, bad binding, mismatch

    @property
    def doc(self) -> state.StateDoc | None:
        return self.snapshot.doc if self.snapshot else None


def load_view(paths: Paths) -> StateView:
    profile = coord.profile_for(paths.claude)
    if profile is None:
        return StateView(None, paths.state, None)
    problems: list[str] = []
    try:
        state_dir, mismatch = coord.bound_state_dir(paths, profile)
    except coord.CoordinationError as exc:
        return StateView(profile, paths.state, None, (str(exc),))
    if mismatch:
        problems.append(mismatch)
    try:
        snapshot = state.read_snapshot(state.profile_dir(state_dir, profile.key), profile.key)
    except state.StateError as exc:
        return StateView(profile, state_dir, None, (*problems, str(exc)))
    if snapshot.changing:
        problems.append("state document changed while it was read; run the command again")
    return StateView(profile, state_dir, snapshot, tuple(problems))


@dataclass(frozen=True)
class ReceiptCheck:
    """intact · missing · conflict (replaced, retargeted, wrong type) · drift (copy edited) · incomplete."""
    status: str
    detail: str
    source_drift: bool | None = None  # symlink: checkout content changed since install


def check_receipt(paths: Paths, receipt: dict) -> ReceiptCheck:
    """Compare a receipt with the installed object, by path and without following links."""
    kind, name, mode = receipt["kind"], receipt["id"], receipt["mode"]
    parent = paths.claude / state.KINDS[kind]
    parent_kind = fsinspect.inspect_path(parent).kind
    if parent_kind == "missing":
        return ReceiptCheck("missing", "install directory is missing")
    if parent_kind != "dir":
        return ReceiptCheck("conflict", f"install directory {parent} is a {parent_kind}, not a plain directory")
    target = parent / name
    try:
        st = os.lstat(target)
    except FileNotFoundError:
        return ReceiptCheck("missing", "managed object is missing")
    except OSError as exc:
        return ReceiptCheck("incomplete", f"unreadable: {exc.strerror or exc}")
    obj = receipt["object"]
    if (st.st_dev, st.st_ino) != (obj["dev"], obj["ino"]) or fsinspect.inspect_path(target).kind != obj["type"]:
        return ReceiptCheck("conflict", "replaced: the object at the destination is not the one installed")
    if mode == "symlink":
        try:
            text = os.readlink(target)
        except OSError as exc:
            return ReceiptCheck("incomplete", f"link unreadable: {exc.strerror or exc}")
        if text != receipt["link_target"]:
            return ReceiptCheck("conflict", f"retargeted: link now points to {text}")
        try:
            # The checkout the link actually points to, never the one --repo names now: a different
            # checkout's content says nothing about what flows through this link.
            now = inventory.inventory_path(parent / receipt["link_target"]).fingerprint
        except inventory.InventoryError as exc:
            return ReceiptCheck("intact", f"link intact; source not verifiable ({exc.strerror})", None)
        return ReceiptCheck("intact", "link intact", now != receipt["source_fingerprint"])
    try:
        now = inventory.inventory_path(target).fingerprint
    except inventory.InventoryError as exc:
        return ReceiptCheck("incomplete", f"copy not verifiable: {exc.strerror} ({exc.filename})")
    if now != receipt["fingerprint"]:
        return ReceiptCheck("drift", "copy changed since install (edited, added or removed entries)")
    return ReceiptCheck("intact", "copy intact")
