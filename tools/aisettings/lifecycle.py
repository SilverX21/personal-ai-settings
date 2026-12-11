"""`install`, `recover` and `rebind`: preview by default, change nothing without --apply.

Install publishes one skill directory or root agent file into a vacant slot below the
Claude configuration root, as a copy or a symlink, and records a receipt. Every apply:

1. takes the profile's writer lock and re-runs every preflight check under it;
2. records a "staging" transaction, stages the object in the state directory on the
   destination filesystem and verifies it with the strict inventory;
3. records "intent" (expected identities and paths) before touching the destination;
4. rechecks the destination, native ownership and the install directory, then publishes
   with a rename that refuses any existing name;
5. verifies the result and commits the receipt in one atomic state write.

`recover` finishes or rolls back an interrupted transaction from what the journal says
and what is observed on disk (`decide`). Anything it cannot attribute to the
transaction is preserved and reported, with the pending record kept.

`rebind` moves the profile's binding to another state or native directory, only while
the bound state holds no receipts and no pending transaction.
"""

from __future__ import annotations

import os
import stat
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import coord, fsinspect, fsops, inventory, ownership, state, status
from .config import Paths, coordination_dir_problem, native_dir_problem, state_dir_problem
from .registries import read_skill_lock

# Test-only fault injection: when set to a directory, the process pauses at a named point
# for which <dir>/arm-<point> exists, after creating <dir>/reached-<point>, until
# <dir>/go-<point> appears. Unset in normal use, so it has no effect.
BARRIER_ENV = "PERSONAL_AI_SETTINGS_TEST_BARRIER"
EXIT_OK, EXIT_BLOCKED, EXIT_USAGE = 0, 1, 2


def _barrier(point: str) -> None:
    folder = os.environ.get(BARRIER_ENV)
    if not folder or not os.path.exists(os.path.join(folder, f"arm-{point}")):
        return
    with open(os.path.join(folder, f"reached-{point}"), "w"):
        pass
    deadline = time.monotonic() + 120
    while not os.path.exists(os.path.join(folder, f"go-{point}")):
        if time.monotonic() > deadline:
            raise RuntimeError(f"test barrier {point} timed out")
        time.sleep(0.01)


class Refused(Exception):
    """A check failed under the lock; nothing was published."""


@dataclass
class Outcome:
    code: int
    lines: list[str] = field(default_factory=list)

    def text(self) -> str:
        return "\n".join(self.lines)


@dataclass(frozen=True)
class Component:
    kind: str
    name: str
    source: Path

    @property
    def key(self) -> str:
        return state.component_key(self.kind, self.name)

    @property
    def section(self) -> str:
        return state.KINDS[self.kind]

    @property
    def is_dir(self) -> bool:
        return self.kind == "skill"


def discover(paths: Paths, kind: str, name: str) -> Component:
    """The named component, as `status` discovers it. Raises ValueError with the choices."""
    names = status.repo_skills(paths.repo) if kind == "skill" else status.repo_agents(paths.repo)
    if name not in names:
        raise ValueError(f"unknown {kind} {name!r}; choose one of: {', '.join(names) or '(none)'}")
    problem = state.name_problem(kind, name)
    if problem:
        raise ValueError(problem)
    return Component(kind, name, paths.repo / state.KINDS[kind] / name)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _repo_alias_problem(paths: Paths, comp: Component) -> str | None:
    names = status.repo_skills(paths.repo) if comp.kind == "skill" else status.repo_agents(paths.repo)
    clash = [n for n in names if state.alias_of(n, comp.name)]
    return f"repository has {comp.kind}s differing only by case or Unicode form: {', '.join(clash)}" if clash else None


def _alias_problem(entries: list[str], name: str, where: Path) -> str | None:
    clash = [e for e in entries if state.alias_of(e, name)]
    if clash:
        return f"{where} has {', '.join(clash)}, which differs from {name} only by case or Unicode form"
    return None


def native_problem(paths: Paths, comp: Component) -> str | None:
    """Native ownership takes precedence. An unavailable check blocks, an absent registry does not."""
    if comp.kind != "skill":
        return None
    # A non-directory native root makes the lock and skills/ look absent (ENOTDIR), yet the
    # registry is broken, not absent: check the root itself first.
    root = fsinspect.inspect_path(paths.agents)
    if root.kind != "missing" and not os.path.isdir(paths.agents):
        return f"native ownership check unavailable: {paths.agents} is a {root.describe()}, not a directory"
    lock = read_skill_lock(paths.native_lock)
    if lock.doc.status == "missing" and lock.doc.error:
        return f"native ownership check unavailable: skills lock is a dangling link ({paths.native_lock})"
    if lock.doc.status not in ("ok", "missing"):
        return (f"native ownership check unavailable: skills lock is {lock.doc.status}"
                f"{': ' + lock.doc.error if lock.doc.error else ''} ({paths.native_lock})")
    listed = [n for n in lock.names if n == comp.name or state.alias_of(n, comp.name)]
    if listed:
        return f"native skills lock lists {', '.join(sorted(listed))}; the native manager owns that name"
    info = fsinspect.inspect_path(paths.native_skills)
    if info.kind == "missing":
        return None
    if info.kind != "dir":
        return f"native ownership check unavailable: {paths.native_skills} is a {info.kind}"
    entries, err = fsinspect.list_dir(paths.native_skills)
    if err:
        return f"native ownership check unavailable: {paths.native_skills}: {err}"
    found = [e for e in entries if e == comp.name or state.alias_of(e, comp.name)]
    if found:
        return f"{paths.native_skills} has {', '.join(found)}; the native manager owns that name"
    return None


# --- preflight (read-only) -----------------------------------------------------------------


@dataclass
class Plan:
    comp: Component
    mode: str
    reasons: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    noop: bool = False
    source_fp: str | None = None
    link_target: str | None = None


def preflight(paths: Paths, comp: Component, mode: str, doc: state.StateDoc | None,
              problems: tuple[str, ...]) -> Plan:
    """Every check install needs, without writing. Run for preview and again under the lock."""
    plan = Plan(comp, mode)
    plan.reasons += problems
    plan.reasons += [c for c in (*_location_problems(paths), _repo_alias_problem(paths, comp)) if c]
    if doc is not None and doc.pending is not None:
        p = doc.pending
        plan.reasons.append(f"pending transaction {p['operation']} ({p['phase']}, {p['kind']} {p['id']}); "
                            "run `recover` first")
    if mode == "symlink":
        plan.link_target = str(coord.real(comp.source))
    try:
        plan.source_fp = inventory.inventory_path(comp.source).fingerprint
    except inventory.InventoryError as exc:
        plan.reasons.append(f"source cannot be verified: {exc.strerror} ({exc.filename})")
    receipt = doc.receipts.get(comp.key) if doc else None
    target = paths.claude / comp.section / comp.name
    if receipt is not None:
        check = ownership.check_receipt(paths, receipt)
        if receipt["mode"] != mode:
            plan.reasons.append(f"installed as {receipt['mode']}; changing mode is not supported")
        elif mode == "symlink" and receipt["link_target"] != plan.link_target:
            # The requested install is a link to a different checkout: the installed one does not
            # satisfy it, and moving a managed link is an update (Phase 3B), not a retry.
            plan.reasons.append(f"installed link points to {receipt['link_target']}, not the requested "
                                f"{plan.link_target}; retargeting a managed link is not supported yet")
        elif mode == "copy" and plan.source_fp is not None and receipt["fingerprint"] != plan.source_fp:
            # Same rule as for links: an installed copy of other content does not satisfy the request,
            # and replacing it is an update (Phase 3B), not a retry.
            plan.reasons.append("installed copy differs from the requested source (another checkout, or the "
                                "source changed since install); updating a managed copy is not supported yet")
        elif check.status == "intact":
            plan.noop = True
            plan.notes.append(f"already installed by receipt {receipt['provenance']['operation']} ({check.detail})")
        if check.status != "intact":
            plan.reasons.append(f"managed {comp.kind} {check.status}: {check.detail}")
    else:
        info = fsinspect.inspect_path(target)
        if info.kind != "missing":
            plan.reasons.append(f"destination {target} is occupied by an unmanaged {info.describe()}; matching content "
                                "or links do not establish ownership")
    parent = paths.claude / comp.section
    root_kind = fsinspect.inspect_path(paths.claude).kind
    if root_kind not in ("dir", "symlink") or not os.path.isdir(paths.claude):
        plan.reasons.append(f"configuration root {paths.claude} is not an existing directory")
    parent_kind = fsinspect.inspect_path(parent).kind
    if parent_kind == "missing":
        plan.notes.append(f"will create {parent}")
    elif parent_kind != "dir":
        plan.reasons.append(f"{parent} is a {parent_kind}, not a plain directory (ADR 0011)")
    else:
        entries, err = fsinspect.list_dir(parent)
        alias = err or _alias_problem(entries, comp.name, parent)
        if alias:
            plan.reasons.append(alias)
    native = native_problem(paths, comp)
    if native:
        plan.reasons.append(native)
    support = fsops.write_support_problem()
    if support:
        plan.reasons.append(support)
    if not plan.noop:
        # Read-only, so the preview reports it too rather than promising an apply that will refuse.
        problem = filesystem_problem(paths, comp.section)
        if problem:
            plan.reasons.append(problem)
    if plan.reasons:
        plan.noop = False
    return plan


def _location_problems(paths: Paths) -> tuple[str | None, ...]:
    """Where the tool may keep its own files; checked by every preview and again before any write."""
    return state_dir_problem(paths), native_dir_problem(paths), coordination_dir_problem(paths)


def _render_plan(plan: Plan, applied: bool) -> Outcome:
    c = plan.comp
    head = f"install {c.kind} {c.name} as {plan.mode}"
    if plan.reasons:
        lines = [f"{head}: blocked (nothing was changed)"] + [f"  ! {r}" for r in plan.reasons]
        return Outcome(EXIT_BLOCKED, lines + [f"    {n}" for n in plan.notes])
    if plan.noop:
        return Outcome(EXIT_OK, [f"{head}: nothing to do"] + [f"    {n}" for n in plan.notes])
    lines = [f"{head}: {'ready' if not applied else 'applying'}", f"    source       {c.source}",
             f"    destination  {Path('<claude>') / c.section / c.name}",
             f"    fingerprint  {plan.source_fp}"]
    if plan.link_target:
        lines.append(f"    link text    {plan.link_target}")
    lines += [f"    {n}" for n in plan.notes]
    if not applied:
        lines.append("preview only; nothing was changed. Re-run with --apply to install.")
    return Outcome(EXIT_OK, lines)


def preview_install(paths: Paths, comp: Component, mode: str) -> Outcome:
    view = ownership.load_view(paths)
    return _render_plan(preflight(paths, comp, mode, view.doc, view.problems), applied=False)


# --- locked session ---------------------------------------------------------------------------


class Session:
    """The profile lock, then (only once every check has passed) the binding and the pinned profile directory.

    `lock` writes nothing but the coordination directory and the lock file. The profile is
    bound to the state directory in `bind`, after preflight and the filesystem check, so a
    blocked or impossible first apply never pins a state directory.
    """

    def __init__(self, paths: Paths) -> None:
        self.paths = paths
        self.lock: coord.ProfileLock | None = None
        self.root_lock: coord.RootLock | None = None
        self.pdir: fsops.Dir | None = None
        self.profile: coord.Profile | None = None

    def lock_profile(self) -> coord.Profile:
        problem = fsops.write_support_problem() or next((p for p in _location_problems(self.paths) if p), None)
        if problem:
            raise Refused(problem)
        profile = coord.profile_for(self.paths.claude)
        if profile is None:
            raise Refused(f"configuration root {self.paths.claude} is not an existing directory")
        coord.prepare_coordination_dir(self.paths)
        self.acquire_writer_locks(profile)
        problem = coord.binding_problem(self.paths, coord.read_binding(self.paths, profile))
        if problem:
            raise Refused(problem)
        self.profile = profile
        return profile

    def acquire_writer_locks(self, profile: coord.Profile) -> None:
        """The coordination lock, then the lock on the root itself. Both non-blocking, so the order
        cannot deadlock; the root lock is what writers with a different coordination directory share."""
        self.lock = coord.ProfileLock(coord.lock_path(self.paths, profile))
        self.lock.acquire()
        self.root_lock = coord.RootLock(profile)
        self.root_lock.acquire()

    def snapshot(self) -> state.StateDoc:
        """The state document under the lock, read without creating anything."""
        return state.read_snapshot(state.profile_dir(self.paths.state, self.profile.key), self.profile.key).doc

    def bind(self, expected: state.StateDoc) -> state.StateDoc:
        """Bind the profile, create and pin its state directory, and re-read the document through it."""
        coord.ensure_binding(self.paths, self.profile)
        os.makedirs(self.paths.state, mode=0o700, exist_ok=True)
        with fsops.Dir.open_trusted(self.paths.state) as root:
            profiles = _child(root, "profiles", create=True)
            with profiles:
                self.pdir = _child(profiles, self.profile.key, create=True)
        doc = state.read_locked(self.pdir, self.profile.key)
        if (doc.receipts, doc.pending) != (expected.receipts, expected.pending):
            raise Refused("state document changed between the check and the write")
        return doc

    def close(self) -> None:
        if self.pdir:
            self.pdir.close()
        if self.root_lock:
            self.root_lock.release()
        if self.lock:
            self.lock.release()


def filesystem_problem(paths: Paths, section: str) -> str | None:
    """Staging must sit on the destination filesystem, or publication cannot be a rename.

    Compares the nearest existing ancestor of the state directory with the install
    directory (or the configuration root when that does not exist yet). Read-only.
    """
    anchor = Path(os.path.abspath(paths.state))
    while not os.path.exists(anchor) and anchor.parent != anchor:
        anchor = anchor.parent
    target = paths.claude / section
    if fsinspect.inspect_path(target).kind != "dir":
        target = paths.claude
    try:
        if os.stat(anchor).st_dev == os.stat(target).st_dev:
            return None
    except OSError as exc:
        return f"filesystem check failed: {_why(exc)}"
    return (f"state directory {paths.state} is not on the same filesystem as {target}; staging must be "
            "(choose a --state-dir on that filesystem)")


def _child(parent: fsops.Dir, name: str, create: bool) -> fsops.Dir:
    if create and parent.lstat(name) is None:
        parent.mkdir(name, 0o700)
    return parent.open_child(name)


def _object_identity(st: os.stat_result) -> dict:
    kind = "symlink" if stat.S_ISLNK(st.st_mode) else "dir" if stat.S_ISDIR(st.st_mode) else "file"
    return {"type": kind, "dev": st.st_dev, "ino": st.st_ino}


def _matches(st: os.stat_result | None, obj: dict) -> bool:
    return st is not None and _object_identity(st) == obj


def _content_ok(where: fsops.Dir, name: str, pending: dict) -> bool:
    try:
        if pending["mode"] == "symlink":
            return where.readlink(name) == pending["link_target"]
        return inventory.inventory_in(where, name).fingerprint == pending["fingerprint"]
    except OSError:
        return False


# --- install apply ----------------------------------------------------------------------------


def apply_install(paths: Paths, comp: Component, mode: str) -> Outcome:
    session = Session(paths)
    head = f"install {comp.kind} {comp.name}"
    try:
        try:
            profile = session.lock_profile()
            doc = session.snapshot()
        except coord.LockBusy as exc:
            return Outcome(EXIT_BLOCKED, [f"{head}: blocked: {exc}"])
        except (Refused, coord.CoordinationError, state.StateError, OSError) as exc:
            return Outcome(EXIT_BLOCKED, [f"{head}: blocked (nothing was changed): {_why(exc)}"])
        plan = preflight(paths, comp, mode, doc, ())
        if plan.reasons or plan.noop:
            return _render_plan(plan, applied=True)
        try:
            doc = session.bind(doc)
        except (Refused, coord.CoordinationError, state.StateError, OSError) as exc:
            return Outcome(EXIT_BLOCKED, [f"{head}: blocked (nothing was published): {_why(exc)}"])
        return _Install(paths, profile, session.pdir, doc, plan).run()
    finally:
        session.close()


class _Install:
    def __init__(self, paths: Paths, profile: coord.Profile, pdir: fsops.Dir, doc: state.StateDoc,
                 plan: Plan) -> None:
        self.paths, self.profile, self.pdir, self.doc, self.plan = paths, profile, pdir, doc, plan
        self.comp = plan.comp
        self.op = uuid.uuid4().hex
        self.head = f"install {self.comp.kind} {self.comp.name} as {plan.mode}"

    def _save(self) -> None:
        state.write(self.pdir, self.doc)

    def run(self) -> Outcome:
        c, plan = self.comp, self.plan
        self.doc.pending = {
            "operation": self.op, "action": "install", "phase": "staging", "kind": c.kind, "id": c.name,
            "destination": state.destination(c.kind, c.name), "mode": plan.mode, "object": None,
            "fingerprint": plan.source_fp if plan.mode == "copy" else None,
            "link_target": plan.link_target, "source_fingerprint": plan.source_fp, "parent": None,
            "source": f"{c.section}/{c.name}", "started_at": _now()}
        self._save()
        _barrier("staging")
        staging = stage = root = parent = None
        try:
            try:
                staging = _child(self.pdir, state.STAGING, create=True)
                staging.mkdir(self.op, 0o700)
                stage = staging.open_child(self.op)
                fsops.probe_exclusive_rename(stage)
                self._stage(stage)
                root, parent, created = self._open_parent()
                if parent.ident[0] != stage.ident[0]:
                    raise fsops.CapabilityError(0, f"state directory {self.paths.state} is not on the same "
                                                   f"filesystem as {parent.path}; staging must be")
            except (Refused, OSError) as exc:
                self._abandon(staging)
                return Outcome(EXIT_BLOCKED, [f"{self.head}: blocked (nothing was published): {_why(exc)}"])
            obj = _object_identity(stage.lstat(state.STAGED_OBJECT))
            self.doc.pending.update(phase="intent", object=obj,
                                    parent={"created": created, "dev": parent.ident[0], "ino": parent.ident[1]})
            self._save()
            _barrier("intent")
            try:
                self._recheck(root, parent)
                fsops.exclusive_rename(stage, state.STAGED_OBJECT, parent, c.name)
            except (Refused, OSError) as exc:
                # The rename is atomic: when it fails, the object is still in staging.
                self._abandon(staging)
                return Outcome(EXIT_BLOCKED, [f"{self.head}: blocked (nothing was published): {_why(exc)}"])
            error = ""
            try:
                parent.fsync()
                stage.fsync()
                _barrier("published")
                verified = (parent.still_at(root, c.section) and _matches(parent.lstat(c.name), obj)
                            and _content_ok(parent, c.name, self.doc.pending))
                if verified:
                    self.doc.receipts[c.key] = self._receipt(obj)
                    self.doc.pending["phase"] = "committed"
                    self._save()
            except OSError as exc:
                verified = False
                error = f" ({_why(exc)})"
            if not verified:
                return Outcome(EXIT_BLOCKED, [
                    f"{self.head}: published, but verification or the receipt commit did not complete{error}",
                    f"  ! pending transaction {self.op} kept; run `recover` (preview first) to finish or "
                    "roll back"])
            _barrier("committed")
            try:
                staging.remove_tree(self.op)
                self.doc.pending = None
                self._save()
            except OSError as exc:
                return Outcome(EXIT_OK, [f"{self.head}: installed and committed",
                                         f"  ! cleanup of transaction {self.op} failed ({_why(exc)}); "
                                         "run `recover` to finish it"])
            return Outcome(EXIT_OK, [f"{self.head}: installed", f"    receipt      {self.op}",
                                     f"    destination  {parent.path / c.name}"])
        finally:
            for handle in (parent, root, stage, staging):
                if handle:
                    handle.close()

    def _stage(self, stage: fsops.Dir) -> None:
        c, plan = self.comp, self.plan
        if plan.mode == "symlink":
            problem = fsops.symlink_problem(stage)
            if problem:
                raise fsops.CapabilityError(0, f"{problem}; no fallback to copy (ADR 0003)")
            stage.symlink(plan.link_target, state.STAGED_OBJECT, c.is_dir)
            _barrier("staged")
            if stage.readlink(state.STAGED_OBJECT) != plan.link_target:
                raise Refused("staged link text differs from the requested target")
        else:
            inventory.copy_into(c.source, stage, state.STAGED_OBJECT)
            _barrier("staged")
            staged = inventory.inventory_in(stage, state.STAGED_OBJECT).fingerprint
            if staged != plan.source_fp:
                raise Refused("source changed during staging (staged copy differs from the verified source)")
        if inventory.inventory_path(c.source).fingerprint != plan.source_fp:
            raise Refused("source changed during staging")

    def _open_parent(self) -> tuple[fsops.Dir, fsops.Dir, bool]:
        root = fsops.Dir.open_trusted(self.paths.claude)
        try:
            if root.ident != self.profile.ident:
                raise Refused(f"configuration root {self.paths.claude} changed during the operation")
            created = False
            st = root.lstat(self.comp.section)
            if st is None:
                root.mkdir(self.comp.section, 0o755)
                root.fsync()
                created = True
            return root, root.open_child(self.comp.section), created
        except BaseException:
            root.close()
            raise

    def _recheck(self, root: fsops.Dir, parent: fsops.Dir) -> None:
        c = self.comp
        if not parent.still_at(root, c.section):
            raise fsops.SubstitutionError(0, f"{parent.path} was replaced after it was checked")
        if parent.lstat(c.name) is not None:
            raise Refused(f"destination {parent.path / c.name} became occupied")
        alias = _alias_problem(parent.names(), c.name, parent.path)
        native = native_problem(self.paths, c)
        if alias or native:
            raise Refused(alias or native)

    def _receipt(self, obj: dict) -> dict:
        p = self.doc.pending
        return {"profile": {"key": self.profile.key, "root": str(self.profile.root)},
                "kind": p["kind"], "id": p["id"], "destination": p["destination"], "mode": p["mode"],
                "object": obj, "fingerprint": p["fingerprint"], "link_target": p["link_target"],
                "source_fingerprint": p["source_fingerprint"],
                "provenance": {"operation": self.op, "action": "install", "repo": str(coord.real(self.paths.repo)),
                               "source": p["source"], "committed_at": _now()}}

    def _abandon(self, staging: fsops.Dir | None) -> None:
        """Nothing was published: remove our staged artifacts and the pending record."""
        try:
            if self.doc.pending["phase"] == "intent":
                self.doc.pending["phase"] = "removing"
                self._save()
            if staging:
                staging.remove_tree(self.op)
            self.doc.pending = None
            self._save()
        except OSError:
            pass  # the pending record stays; `recover` discards the staging area


def _why(exc: BaseException) -> str:
    if isinstance(exc, OSError) and exc.strerror:
        return f"{exc.strerror}" + (f" ({exc.filename})" if exc.filename else "")
    return str(exc)


# --- recovery ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class Observation:
    stage: str   # absent · ours · partial (identity only) · foreign · unknown
    dest: str    # absent · ours · modified · foreign · parent-changed · unknown
    detail: str = ""


def decide(phase: str, obs: Observation) -> tuple[str, str]:
    """(action, reason). Actions: discard · finish · unpublish · blocked. Pure, so every row is testable."""
    if phase == "staging":
        return "discard", "staging never finished; nothing was published"
    if phase == "committed":
        return "finish", "receipt is committed; only transaction leftovers remain"
    if phase == "removing":
        if obs.stage in ("ours", "partial", "absent"):
            return "discard", "removal of the verified staged object was interrupted"
    elif obs.stage == "ours":
        return "discard", "staged object is in staging, verified as the transaction's"
    if obs.stage == "absent" and obs.dest == "ours":
        return "unpublish", "published but not committed; the installed object matches the journal"
    if obs.stage == "absent" and obs.dest == "absent":
        if phase == "rolling-back":
            return "discard", "rollback already removed the object"
        return "discard", "the transaction's object no longer exists in staging or at the destination"
    return "blocked", (f"cannot attribute what is on disk to the transaction (staged: {obs.stage}, "
                       f"destination: {obs.dest}){'; ' + obs.detail if obs.detail else ''}")


def _observe(paths: Paths, pending: dict, pdir: fsops.Dir) -> Observation:
    obj, name = pending["object"], pending["id"]
    section = state.KINDS[pending["kind"]]
    stage_obs = "absent"
    try:
        with _child(pdir, state.STAGING, create=False) as staging, staging.open_child(pending["operation"]) as op:
            st = op.lstat(state.STAGED_OBJECT)
            if st is not None and obj is not None:
                if not _matches(st, obj):
                    stage_obs = "foreign"
                else:
                    stage_obs = "ours" if _content_ok(op, state.STAGED_OBJECT, pending) else "partial"
            elif st is not None:
                stage_obs = "unknown"
    except FileNotFoundError:
        pass
    except OSError as exc:
        return Observation("unknown", "unknown", f"staging unreadable: {_why(exc)}")
    dest_obs = "absent"
    try:
        with fsops.Dir.open_trusted(paths.claude) as root:
            pst = root.lstat(section)
            if pst is None and pending["parent"] is not None:
                return Observation(stage_obs, "parent-changed", f"{root.path / section}, recorded by the "
                                   "transaction, is gone (renamed or removed)")
            if pst is not None:
                parent_ok = (pending["parent"] is not None and stat.S_ISDIR(pst.st_mode)
                             and (pst.st_dev, pst.st_ino) == (pending["parent"]["dev"], pending["parent"]["ino"]))
                if not parent_ok:
                    return Observation(stage_obs, "parent-changed", f"{root.path / section} is not the directory "
                                       "the transaction recorded")
                with root.open_child(section) as parent:
                    st = parent.lstat(name)
                    if st is not None:
                        if not _matches(st, obj):
                            dest_obs = "foreign"
                        else:
                            dest_obs = "ours" if _content_ok(parent, name, pending) else "modified"
    except OSError as exc:
        return Observation(stage_obs, "unknown", f"destination unreadable: {_why(exc)}")
    return Observation(stage_obs, dest_obs)


def _describe_pending(paths: Paths, state_dir: Path, profile: coord.Profile, pending: dict) -> list[str]:
    stage = state.profile_dir(state_dir, profile.key) / state.STAGING / pending["operation"]
    return [f"    operation    {pending['operation']} ({pending['action']}, phase {pending['phase']})",
            f"    component    {pending['kind']} {pending['id']} as {pending['mode']}",
            f"    destination  {paths.claude / pending['destination']}",
            f"    staging      {stage}"]


def recover(paths: Paths, apply: bool) -> Outcome:
    if not apply:
        return _recover_preview(paths)
    session = Session(paths)
    try:
        try:
            profile = session.lock_profile()
            doc = session.snapshot()
        except coord.LockBusy as exc:
            return Outcome(EXIT_BLOCKED, [f"recover: blocked: {exc}"])
        except state.StateError as exc:
            return Outcome(EXIT_BLOCKED, [f"recover: blocked: {exc}"])
        except (Refused, coord.CoordinationError, OSError) as exc:
            return Outcome(EXIT_BLOCKED, [f"recover: blocked (nothing was changed): {_why(exc)}"])
        if doc.pending is None:
            return Outcome(EXIT_OK, ["recover: nothing pending"])
        try:
            doc = session.bind(doc)
        except (Refused, coord.CoordinationError, state.StateError, OSError) as exc:
            return Outcome(EXIT_BLOCKED, [f"recover: blocked (nothing was changed): {_why(exc)}"])
        return _Recovery(paths, profile, session.pdir, doc).run()
    finally:
        session.close()


def _plan_recovery(paths: Paths, doc: state.StateDoc, pdir: fsops.Dir) -> tuple[Observation, str, str]:
    """(observation, action, reason) for the pending transaction. Shared by preview and apply so the
    preview always shows what apply will do."""
    p = doc.pending
    if p["phase"] == "committed" and state.component_key(p["kind"], p["id"]) not in doc.receipts:
        return Observation("-", "-"), "blocked", "committed transaction has no receipt; preserved for review"
    obs = _observe(paths, p, pdir) if p["phase"] not in ("staging", "committed") else Observation("-", "-")
    action, reason = decide(p["phase"], obs)
    return obs, action, reason


def _recover_preview(paths: Paths) -> Outcome:
    view = ownership.load_view(paths)
    if view.profile is None:
        return Outcome(EXIT_OK, [f"recover: configuration root {paths.claude} does not exist; nothing to recover"])
    if view.doc is None:
        return Outcome(EXIT_BLOCKED, ["recover: state cannot be read (nothing was changed)"]
                       + [f"  ! {p}" for p in view.problems])
    pending = view.doc.pending
    if pending is None:
        return Outcome(EXIT_OK, ["recover: nothing pending"] + [f"  ! {p}" for p in view.problems])
    lines = ["recover: pending transaction"] + _describe_pending(paths, view.state_dir, view.profile, pending)
    support = fsops.write_support_problem()
    if support:
        return Outcome(EXIT_BLOCKED, lines + [f"  ! {support}"])
    pdir_path = state.profile_dir(view.state_dir, view.profile.key)
    try:
        with fsops.Dir.open_trusted(pdir_path) as pdir:
            _, action, reason = _plan_recovery(paths, view.doc, pdir)
    except OSError as exc:
        return Outcome(EXIT_BLOCKED, lines + [f"  ! state directory unreadable: {_why(exc)}"])
    lines.append(f"    plan         {action}: {reason}")
    lines += [f"  ! {p}" for p in view.problems]
    lines.append("preview only; nothing was changed. Re-run with --apply to recover.")
    return Outcome(EXIT_BLOCKED if action == "blocked" else EXIT_OK, lines)


class _Recovery:
    def __init__(self, paths: Paths, profile: coord.Profile, pdir: fsops.Dir, doc: state.StateDoc) -> None:
        self.paths, self.profile, self.pdir, self.doc = paths, profile, pdir, doc
        self.pending = doc.pending

    def _save(self) -> None:
        state.write(self.pdir, self.doc)

    def run(self) -> Outcome:
        p = self.pending
        lines = ["recover: pending transaction"] + _describe_pending(self.paths, self.paths.state, self.profile, p)
        obs, action, reason = _plan_recovery(self.paths, self.doc, self.pdir)
        lines.append(f"    plan         {action}: {reason}")
        if action == "blocked":
            return Outcome(EXIT_BLOCKED, lines + ["  ! everything was preserved and the pending record kept"])
        try:
            if action == "unpublish":
                moved = self._unpublish()
                if not moved:
                    return Outcome(EXIT_BLOCKED, lines + [
                        "  ! the object at the destination changed before it could be moved; left in place, pending "
                        "record kept"])
                obs = _observe(self.paths, p, self.pdir)
                action, reason = decide(p["phase"], obs)
                if action != "discard":
                    return Outcome(EXIT_BLOCKED, lines + [f"  ! after moving: {reason}; preserved in staging"])
            self._discard()
        except (OSError, Refused) as exc:
            return Outcome(EXIT_BLOCKED, lines + [f"  ! recovery stopped: {_why(exc)}; run recover again"])
        if p["phase"] == "committed":
            done = "finished; receipt kept"
        elif obs.stage == "absent" and obs.dest == "absent":
            done = "pending record cleared; nothing of the transaction remained; the slot is vacant"
        else:
            done = "rolled back; the slot is vacant"
        return Outcome(EXIT_OK, lines + [f"recover: {done}"])

    def _unpublish(self) -> bool:
        p = self.pending
        p["phase"] = "rolling-back"
        self._save()
        _barrier("rollback-intent")
        section = state.KINDS[p["kind"]]
        with fsops.Dir.open_trusted(self.paths.claude) as root, root.open_child(section) as parent, \
                _child(self.pdir, state.STAGING, create=True) as staging:
            if staging.lstat(p["operation"]) is None:
                staging.mkdir(p["operation"], 0o700)
            with staging.open_child(p["operation"]) as op:
                # Identity and content are rechecked right before the move: an object edited since it
                # was observed stays where it is instead of being moved out of the destination.
                if (parent.ident != (p["parent"]["dev"], p["parent"]["ino"]) or not parent.still_at(root, section)
                        or not _matches(parent.lstat(p["id"]), p["object"])
                        or not _content_ok(parent, p["id"], p)):
                    return False
                _barrier("rollback-checked")
                fsops.exclusive_rename(parent, p["id"], op, state.STAGED_OBJECT)
                parent.fsync()
                op.fsync()
        _barrier("rollback-moved")
        return True

    def _discard(self) -> None:
        """Delete this transaction's staging area. A verified object is marked `removing` first, so an
        interrupted delete resumes instead of looking like an edited object."""
        if self.pending["phase"] in ("intent", "rolling-back"):
            self.pending["phase"] = "removing"
            self._save()
            _barrier("removing")
        if self.pdir.lstat(state.STAGING) is not None:
            with self.pdir.open_child(state.STAGING) as staging:
                staging.remove_tree(self.pending["operation"])
        self.doc.pending = None
        self._save()



# --- rebind -----------------------------------------------------------------------------------


def _rebind_plan(paths: Paths, profile: coord.Profile) -> tuple[coord.Binding | None, list[str], list[str]]:
    """(current binding, blocking reasons, notes). Read-only; run again under the lock on apply."""
    current = coord.read_binding(paths, profile)
    if current is None:
        return None, [], []
    reasons = [p for p in _location_problems(paths) if p]
    notes = [f"state   {current.state_dir} -> {coord.real(paths.state)}",
             f"native  {current.native_dir} -> {coord.native_dir(paths)}"]
    if coord.real(Path(current.state_dir)) == coord.real(paths.state):
        return current, reasons, notes  # only the native directory moves; nothing can be hidden
    try:
        old = state.read_snapshot(state.profile_dir(Path(current.state_dir), profile.key), profile.key).doc
    except state.StateError as exc:
        reasons.append(f"the currently bound state cannot be read, so it may hold receipts or a pending "
                       f"transaction: {exc}")
        return current, reasons, notes
    if old.pending is not None:
        reasons.append(f"the currently bound state has pending transaction {old.pending['operation']}; run "
                       f"`recover` with --state-dir {current.state_dir} first")
    if old.receipts:
        reasons.append(f"the currently bound state holds {len(old.receipts)} receipt(s); moving receipts is not "
                       "supported, and rebinding would leave those components unmanaged")
    try:
        new = state.read_snapshot(state.profile_dir(paths.state, profile.key), profile.key).doc
        if new.receipts or new.pending:
            notes.append(f"the new state directory already holds {len(new.receipts)} receipt(s)"
                         f"{' and a pending transaction' if new.pending else ''} for this profile")
    except state.StateError as exc:
        reasons.append(f"the new state directory holds unreadable state for this profile: {exc}")
    return current, reasons, notes


def rebind(paths: Paths, apply: bool) -> Outcome:
    """Move the profile's binding to the given --state-dir and --agents-dir.

    Allowed only while the currently bound state holds neither receipts nor a pending
    transaction, so nothing managed or unfinished can be hidden. The old state directory
    is left as it is.
    """
    profile = coord.profile_for(paths.claude)
    if profile is None:
        return Outcome(EXIT_OK, [f"rebind: configuration root {paths.claude} does not exist; nothing is bound"])
    session = Session(paths)
    try:
        if apply:
            try:
                problem = fsops.write_support_problem()
                if problem:
                    raise Refused(problem)
                coord.prepare_coordination_dir(paths)
                session.acquire_writer_locks(profile)
            except (Refused, coord.CoordinationError, OSError) as exc:
                return Outcome(EXIT_BLOCKED, [f"rebind: blocked (nothing was changed): {_why(exc)}"])
        try:
            current, reasons, notes = _rebind_plan(paths, profile)
        except coord.CoordinationError as exc:
            return Outcome(EXIT_BLOCKED, [f"rebind: blocked (nothing was changed): {exc}",
                                          "  ! fix or remove the binding file by hand after checking its state"])
        if current is None:
            return Outcome(EXIT_OK, ["rebind: the profile is not bound yet; the first install --apply binds it"])
        if coord.binding_problem(paths, current) is None:
            return Outcome(EXIT_OK, ["rebind: already bound to these directories; nothing to do"])
        lines = [f"rebind profile {profile.key}"] + [f"    {n}" for n in notes]
        if reasons:
            return Outcome(EXIT_BLOCKED, lines + ["rebind: blocked (nothing was changed)"]
                           + [f"  ! {r}" for r in reasons])
        if not apply:
            return Outcome(EXIT_OK, lines + ["preview only; nothing was changed. Re-run with --apply to rebind."])
        try:
            coord.write_binding(paths, profile)
        except OSError as exc:
            return Outcome(EXIT_BLOCKED, lines + [f"  ! binding not written: {_why(exc)}"])
        return Outcome(EXIT_OK, lines + ["rebind: done; the old state directory was left as it is"])
    finally:
        session.close()
