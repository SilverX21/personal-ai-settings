"""Check, preview or manage project guidance with a private receipt."""

import argparse
import copy
import uuid
from contextlib import ExitStack, contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import sys
import subprocess


ROOT = Path(__file__).resolve().parents[1]
REFERENCES = {"dotnet-master": "error-handling.md", "azure-master": "networking.md"}
INSTRUCTIONS = ("AGENTS.md", "CLAUDE.md")


def read_file(path):
    """Pin each directory while opening its child. Never follow file links."""
    path = path.absolute()
    with ExitStack() as stack:
        parent = None
        for part in path.parts[:-1]:
            parent = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
            stack.callback(os.close, parent)
        before = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
            raise ValueError
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        fd = os.open(path.name, flags, dir_fd=parent)
        stack.callback(os.close, fd)
        info = os.fstat(fd)
        if not os.path.samestat(before, info) or info.st_nlink != 1:
            raise ValueError
        with os.fdopen(fd, "rb", closefd=False) as stream:
            return stream.read()


def desired_files():
    files = {}
    for name in INSTRUCTIONS:
        template = read_file(ROOT / "tools/guidance" / (name + ".in"))
        files[name] = template.replace(b"{skill}", str(ROOT / "skills/dotnet-master/SKILL.md").encode())
    for skill, reference in REFERENCES.items():
        if not read_file(ROOT / "skills" / skill / "SKILL.md").strip():
            raise ValueError
        relative = f"{skill}/references/{reference}"
        files["guidance/" + relative] = read_file(ROOT / "skills" / relative)
    if not all(data.strip() for data in files.values()):
        raise ValueError
    return {name: sha256(data).hexdigest() for name, data in files.items()}


def unique_keys(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def pinned_snapshot(path, digest, names, project):
    if not path or not digest:
        raise ValueError
    data = read_file(path)
    if sha256(data).hexdigest() != digest:
        raise ValueError
    snapshot = json.loads(data, object_pairs_hook=unique_keys)
    expected = snapshot["expected"]
    identity = "unbound"
    if "project_root" in snapshot:
        if snapshot["project_root"] != str(project):
            raise ValueError
        identity = "project matched"
    if not isinstance(expected, dict) or expected.keys() != names:
        raise ValueError
    if not all(re.fullmatch("[0-9a-f]{64}", value) for value in expected.values()):
        raise ValueError
    return snapshot, f"Baseline SHA-256 {digest} ({identity})"


def load_baseline(path, digest, names, project):
    if path is None and digest is None:
        return {}, "No baseline"
    snapshot, provenance = pinned_snapshot(path, digest, names, project)
    return snapshot["expected"], provenance


def classify(actual, desired, prior):
    if actual == desired:
        return "current"
    if prior is None:
        return "unknown"
    return "stale" if actual == prior else "locally changed"


def show_plan(project, provenance, rows, blocked, managed):
    print(f"Preview only for {str(project)!r}")
    print(provenance)
    proposed = 0
    for name, status, actual, desired in rows:
        if status == "current":
            print(f"keep  {name}")
        elif managed and name != managed:
            print(f"observe  {name} ({status})")
        elif blocked:
            print(f"review  {name} ({status})")
        else:
            action = "create" if status == "missing" else "update"
            print(f"{action}  {name} ({status})")
            print(f"  SHA-256  {actual or 'absent'} -> {desired}")
            proposed += 1
    print(f"{proposed} proposed" + (" (blocked)" if blocked else ""))


MANAGED = "guidance/dotnet-master/references/error-handling.md"
SOURCE = "skills/dotnet-master/references/error-handling.md"


class GuidanceError(ValueError):
    """A fixed diagnostic safe to show without file contents."""


def require(condition, message):
    if not condition:
        raise GuidanceError(message)


def fingerprint(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def identity(path):
    info = path.lstat()
    return [info.st_dev, info.st_ino]


def git(project, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    return subprocess.check_output(
        ["git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-C", project, *args],
        env=env, stderr=subprocess.DEVNULL, timeout=10,
    ).decode(errors="surrogateescape").removesuffix("\n")


def worktree(project):
    root, directory = git(project, "rev-parse", "--show-toplevel", "--absolute-git-dir").split("\n")
    require(root == str(project), "expected physical Git worktree root")
    directory = Path(directory).resolve(strict=True)
    return {"root_id": identity(project), "git_dir": str(directory), "git_id": identity(directory)}


def deployed(project, expected):
    target = project / MANAGED
    info = target.lstat()
    return {"source": SOURCE, "sha256": expected[MANAGED], "mode": stat.S_IMODE(info.st_mode),
            "identity": [info.st_dev, info.st_ino]}


def untracked_head(project, names):
    # Git pathspecs can miss tracked aliases on case-insensitive volumes.
    protected = set()
    parents = set()
    for name in names:
        parent = project
        path = Path(name)
        for part in path.parts:
            entries = os.listdir(parent)
            require(all(entry == part or entry.casefold() != part.casefold() for entry in entries),
                    "ambiguous guidance spelling")
            parent = parent / part
            protected.add(str(parent.relative_to(project)).casefold())
            if parent != project / path:
                require(part in entries and stat.S_ISDIR(parent.lstat().st_mode),
                        "unsafe guidance directory")
        parents.add(parent.parent)
    for parent in parents - {project}:
        require(git(parent, "rev-parse", "--show-toplevel") == str(project),
                "guidance belongs to a different worktree")

    def tracked(output):
        return any(entry.casefold() in protected for entry in output.split("\0"))

    require(not tracked(git(project, "ls-files", "-z")), "guidance already in Git index")
    head = git(project, "rev-parse", "--revs-only", "HEAD")
    if head:
        require(not tracked(git(project, "ls-tree", "-rz", "--name-only", head)),
                "guidance tracked at HEAD")
    return head or "unborn"


def creation_evidence(args, project, names):
    require(args.created and args.created_sha256, "supply both pinned records")
    data = read_file(args.created)
    require(sha256(data).hexdigest() == args.created_sha256, "creation digest mismatch")
    entries = [json.loads(line) for line in data.splitlines()]
    require(all(isinstance(e, list) and len(e) == 2 and isinstance(e[0], str)
                and type(e[1]) is int for e in entries), "invalid creation inventory")
    recorded = unique_keys(entries)
    require(recorded.keys() == names, "unexpected creation paths")
    require(all((project / name).lstat().st_ino == recorded[name] for name in names),
            "creation identity mismatch")
    return {"schema": 1, "created_sha256": args.created_sha256}


def fresh_evidence(snapshot, project, tree, names, files):
    # Compare canonical values, never traverse paths supplied by the evidence.
    require(snapshot.keys() == {"project_root", *tree, "expected", "identities", "modes",
                                "head", "settings_head"}, "unexpected fresh evidence fields")
    for key in ("head", "settings_head"):
        require(re.fullmatch("[0-9a-f]{40}|[0-9a-f]{64}", snapshot[key]), "invalid reviewed HEAD")
    for key in ("identities", "modes"):
        require(isinstance(snapshot[key], dict) and snapshot[key].keys() == names,
                "unexpected fresh evidence paths")
    for key, value in tree.items():
        require(snapshot[key] == value, "reviewed worktree changed")
    for name in names:
        info = (project / name).lstat()
        valid = (stat.S_ISREG(info.st_mode) and info.st_nlink == 1 if name in files
                 else stat.S_ISDIR(info.st_mode))
        require(valid and snapshot["identities"][name] == [info.st_dev, info.st_ino]
                and snapshot["modes"][name] == oct(stat.S_IMODE(info.st_mode)),
                "reviewed path identity, type or mode changed")
    # JSON booleans and floats compare equal to some integers in Python.
    for pair in (snapshot["root_id"], snapshot["git_id"], *snapshot["identities"].values()):
        require(all(type(number) is int for number in pair), "invalid reviewed identity")
    return {"schema": 2, "provenance": "fresh-review"}


def proposal(args, project, files):
    require(args.manage == MANAGED, "supply the exact --manage path")
    if args.fresh_review:
        require(args.baseline and ".." not in args.baseline.parts, "use a physical baseline path")
    snapshot, provenance = pinned_snapshot(args.baseline, args.sha256, files.keys(), project)
    evidence = snapshot["expected"]
    names = set(files)
    for name in files:
        names.update(str(p) for p in Path(name).parents if p != Path("."))
    tree = worktree(project)
    head = untracked_head(project, files)
    for name in files:
        require(sha256(read_file(project / name)).hexdigest() == evidence[name],
                "project differs from adoption evidence")
    if args.fresh_review:
        origin = fresh_evidence(snapshot, project, tree, names, files)
        settings_head = (git(ROOT, "rev-parse", "--revs-only", "HEAD") or "unborn"
                         if (ROOT / ".git").exists() else "unavailable")
        provenance = (f"fresh-review {provenance}\nReviewed project HEAD {snapshot['head']} "
                      f"(current {head})\nReviewed settings HEAD {snapshot['settings_head']} "
                      f"(current {settings_head})")
    else:
        require(not {"identities", "modes"}.issubset(snapshot),
                "reviewed inventories require --fresh-review")
        origin = creation_evidence(args, project, names)
    payload = {**origin, "project_root": str(project), "worktree": tree, "head": head,
               "expected": evidence, "managed": {MANAGED: deployed(project, evidence)},
               "baseline_sha256": args.sha256}
    payload["revision"] = fingerprint(payload)
    return payload, fingerprint([payload, files]), provenance


@contextmanager
def state_directory(project, create, lock=False):
    """Use only the private state tree, never a caller-selected receipt path."""
    import fcntl

    home = Path.home()
    require(home.is_absolute() and home == home.resolve(strict=True), "unsafe home path")
    state = home / ".local/state/personal-ai-settings/projects" / sha256(os.fsencode(project)).hexdigest()
    for root in (ROOT, project):
        require(not state.is_relative_to(root), "state overlaps a worktree")
    with ExitStack() as stack:
        parent = None
        for index, part in enumerate(state.parts):
            if create and index >= len(home.parts):
                try:
                    os.mkdir(part, 0o700, dir_fd=parent)
                    os.fsync(parent)
                except FileExistsError:
                    pass
            fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
            stack.callback(os.close, fd)
            if index >= len(home.parts) - 1:
                info = os.fstat(fd)
                mask = 0o077 if index >= len(state.parts) - 3 else 0o022
                require(info.st_uid == os.getuid() and not info.st_mode & mask, "unsafe state directory")
            parent = fd
        if create or lock:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield fd


def adopt(args, project, files):
    record, token, provenance = proposal(args, project, files)
    print(f"Adoption preview for {str(project)!r}")
    print(provenance)
    if not args.fresh_review:
        print(f"Creation SHA-256 {args.created_sha256}")
    print(f"Manage only {MANAGED}")
    print(f"Deployed {record['expected'][MANAGED]}  Desired {files[MANAGED]}")
    if args.confirm is None:
        print(f"To record ownership only, repeat with --confirm {token}")
        return
    require(args.confirm == token, "proposal changed or confirmation invalid")
    with state_directory(project, True) as directory:
        require(not os.listdir(directory), "existing state requires review")
        require(proposal(args, project, desired_files())[1] == token, "proposal changed")
        fd = os.open("receipt.pending", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o600, dir_fd=directory)
        with os.fdopen(fd, "w") as stream:
            json.dump(record, stream, sort_keys=True, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        # Publish only complete bytes, without replacing an existing receipt.
        os.link("receipt.pending", "receipt.json", src_dir_fd=directory, dst_dir_fd=directory,
                follow_symlinks=False)
        os.unlink("receipt.pending", dir_fd=directory)
        os.fsync(directory)
    print("Ownership recorded. Project unchanged.")


def validate_state(directory, recovery=False):
    for name in os.listdir(directory):
        if name == "receipt.json" or (recovery and name == "pending.json"):
            continue
        require(re.fullmatch("tx-[0-9a-f]{32}", name), "incomplete receipt state")
        info = os.stat(name, dir_fd=directory, follow_symlinks=False)
        require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and
                stat.S_IMODE(info.st_mode) == 0o700, "unsafe transaction directory")


def receipt_baseline(project, names):
    with state_directory(project, False) as directory:
        validate_state(directory)
        record = read_json(directory, "receipt.json")
    validate_receipt(record, project, names)
    return record["expected"], f"Receipt {record['revision']} (manages only {MANAGED})"


def validate_receipt(record, project, names, live=True):
    require(isinstance(record, dict), "invalid receipt")
    record = record.copy()
    revision = record.pop("revision")
    require(type(record["schema"]) is int and record["schema"] in (1, 2) and
            fingerprint(record) == revision, "invalid receipt revision")
    if "transaction" in record:
        transaction_id(record)
        del record["transaction"]
    if record["schema"] == 1:
        require(re.fullmatch("[0-9a-f]{64}", record.pop("created_sha256")), "invalid creation pin")
    else:
        require(record.pop("provenance") == "fresh-review", "invalid review provenance")
    require(record.keys() == {"schema", "project_root", "worktree", "head", "expected",
                              "managed", "baseline_sha256"},
            "unexpected receipt fields")
    require(re.fullmatch(r"unborn|[0-9a-f]{40}|[0-9a-f]{64}", record["head"]), "invalid HEAD")
    require(isinstance(record["expected"], dict) and record["expected"].keys() == names,
            "invalid observed paths")
    hashes = [record["baseline_sha256"], *record["expected"].values()]
    require(all(re.fullmatch("[0-9a-f]{64}", value) for value in hashes), "invalid receipt hash")
    untracked_head(project, names)
    require(record["project_root"] == str(project) and record["worktree"] == worktree(project),
            "receipt worktree mismatch")
    expected = record["expected"]
    require(isinstance(record["managed"], dict) and record["managed"].keys() == {MANAGED},
            "invalid managed path")
    if live:
        require(record["managed"] == {MANAGED: deployed(project, expected)},
                "receipt file identity mismatch")



TARGET = Path(MANAGED).name
NAMES = {*INSTRUCTIONS, *(f"guidance/{k}/references/{v}" for k, v in REFERENCES.items())}


@contextmanager
def child_directory(parent, name):
    fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    try:
        yield fd
    finally:
        os.close(fd)


@contextmanager
def destination(project):
    with ExitStack() as stack:
        parent = None
        for part in (project / MANAGED).parent.parts:
            parent = stack.enter_context(child_directory(parent, part))
        yield parent


def write_new(directory, name, data, mode=0o600):
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    fd = os.open(name, flags, 0o600, dir_fd=directory)
    with os.fdopen(fd, "wb") as stream:
        stream.write(data)
        stream.flush()
        os.fchmod(fd, mode)
        os.fsync(fd)
        return os.fstat(fd)


def read_at(directory, name, private=True, links=1):
    info = os.stat(name, dir_fd=directory, follow_symlinks=False)
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == links and
            info.st_uid == os.getuid(), "unsafe transaction file")
    if private:
        require(stat.S_IMODE(info.st_mode) == 0o600, "unsafe private file mode")
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    with os.fdopen(fd, "rb") as stream:
        require(os.path.samestat(info, os.fstat(fd)), "file changed while opening")
        return stream.read(), info


def read_json(directory, name):
    return json.loads(read_at(directory, name)[0], object_pairs_hook=unique_keys)


def encode(record):
    return json.dumps(record, sort_keys=True, indent=2).encode()


def verify_file(directory, name, record, links=1):
    data, info = read_at(directory, name, private=False, links=links)
    managed = record["managed"][MANAGED]
    require([info.st_dev, info.st_ino] == managed["identity"] and
            stat.S_IMODE(info.st_mode) == managed["mode"] and
            sha256(data).hexdigest() == record["expected"][MANAGED],
            "managed file changed, preserve all versions")
    return data


def verify_parent(project, parent):
    require(os.path.samestat(os.fstat(parent), (project / MANAGED).parent.lstat()),
            "destination directory changed")


def publish(directory, name, parent):
    # A crash can leave only the source link if an editor deletes the other one.
    # Persist intent first so recovery never mistakes this for an untouched gap.
    write_new(directory, name + ".linking", b"")
    os.fsync(directory)
    # A concurrent editor can win this race. Never overwrite its file.
    os.link(name, TARGET, src_dir_fd=directory, dst_dir_fd=parent, follow_symlinks=False)
    os.fsync(parent)
    os.unlink(name, dir_fd=directory)
    os.fsync(directory)


def transaction_id(record):
    transaction = record["transaction"]
    require(re.fullmatch("tx-[0-9a-f]{32}", transaction["id"]) and
            transaction["action"] in ("apply", "rollback") and
            re.fullmatch("[0-9a-f]{64}", transaction["prior"]), "invalid transaction")
    return transaction["id"]


def backup(directory, record):
    with child_directory(directory, transaction_id(record)) as tx:
        before = read_json(tx, "before.json")
        data = read_at(tx, "backup")[0]
        require(isinstance(before, dict), "invalid backup receipt")
        for field in ("schema", "baseline_sha256", "created_sha256", "provenance"):
            require(before.get(field) == record.get(field), "transaction provenance changed")
        require(before.pop("revision") == record["transaction"]["prior"] == fingerprint(before)
                and sha256(data).hexdigest() == before["expected"][MANAGED], "damaged backup")
        return data


def check_metadata(path, state_fd):
    info = path.lstat()
    require(not info.st_mode & 0o7000 and not getattr(info, "st_flags", 0) and
            info.st_gid == os.fstat(state_fd).st_gid, "unsupported flags, special mode or group")
    if sys.platform == "darwin":
        # macOS Python lacks listxattr. The mode suffix reports ACLs and attributes.
        listing = subprocess.run(["/bin/ls", "-ldne@", path], capture_output=True,
                                 timeout=5, check=True, env={"LC_ALL": "C"})
        # macOS attaches provenance automatically to newly created files.
        lines = listing.stdout.splitlines()
        plain = len(lines) == 1 and lines[0][10:11] == b" "
        provenance = (len(lines) == 2 and lines[0][10:11] == b"@" and
                      re.fullmatch(rb"\s*com\.apple\.provenance\s+[0-9]+\s*", lines[1]))
        require(not listing.stderr and (plain or provenance), "unsupported metadata")
    else:
        require(hasattr(os, "listxattr") and not os.listxattr(path, follow_symlinks=False),
                "unsupported metadata")


def reviewed_change(directory, parent, project, action):
    record = read_json(directory, "receipt.json")
    validate_receipt(record, project, NAMES)
    verify_parent(project, parent)
    original = verify_file(parent, TARGET, record)
    check_metadata(project / MANAGED, directory)
    require(os.fstat(directory).st_dev == os.fstat(parent).st_dev,
            "state and destination must be on the same filesystem")
    for name in NAMES - {MANAGED}:
        require(sha256(read_file(project / name)).hexdigest() == record["expected"][name],
                "observed guidance changed")
    if action == "apply":
        require(link_status() == 0, "skill links changed")
        data = read_file(ROOT / SOURCE)
        desired = desired_files()
        require(sha256(data).hexdigest() == desired[MANAGED], "source changed")
    else:
        if record.get("transaction", {}).get("action") != "apply":
            return None
        data = backup(directory, record)
        desired = sha256(data).hexdigest()
    if data == original:
        return None
    token = fingerprint([action, record["revision"], MANAGED, SOURCE, desired])
    return record, original, data, token


def commit_change(directory, parent, project, action, change):
    record, original, data, _ = change
    txid = "tx-" + uuid.uuid4().hex
    os.mkdir(txid, 0o700, dir_fd=directory)
    with child_directory(directory, txid) as tx:
        write_new(tx, "before.json", encode(record))
        write_new(tx, "backup", original)
        mode = record["managed"][MANAGED]["mode"]
        stage = write_new(tx, "stage", data, mode)
        updated = copy.deepcopy(record)
        updated["transaction"] = {"id": txid, "action": action, "prior": record["revision"]}
        updated["expected"][MANAGED] = sha256(data).hexdigest()
        updated["managed"][MANAGED].update(identity=[stage.st_dev, stage.st_ino],
                                           sha256=updated["expected"][MANAGED])
        del updated["revision"]
        updated["revision"] = fingerprint(updated)
        write_new(tx, "next.json", encode(updated))
        write_new(tx, "marker", encode(updated))
        os.fsync(tx)
        os.fsync(directory)
        require(backup(directory, updated) == original, "backup verification failed")
        verify_file(tx, "stage", updated)
        validate_state(directory)
        require(reviewed_change(directory, parent, project, action) == change, "inputs changed")
        os.rename("marker", "pending.json", src_dir_fd=tx, dst_dir_fd=directory)
        os.fsync(directory)
        os.rename(TARGET, "captured", src_dir_fd=parent, dst_dir_fd=tx)
        os.fsync(tx)
        os.fsync(parent)
        verify_file(tx, "captured", record)
        verify_parent(project, parent)
        publish(tx, "stage", parent)
        validate_receipt(updated, project, NAMES)
        require(read_json(tx, "next.json") == updated and
                recovery_state(directory, tx, parent, project, record, updated)
                == "undo uncommitted publication", "publication changed")
        os.replace("next.json", "receipt.json", src_dir_fd=tx, dst_dir_fd=directory)
        os.fsync(directory)
        require(recovery_state(directory, tx, parent, project, record, updated)
                == "finalize committed receipt", "commit changed")
        os.unlink("pending.json", dir_fd=directory)
        os.fsync(directory)
    print(f"{action} complete  {txid}")


def recovery_state(directory, tx, parent, project, before, after):
    verify_parent(project, parent)
    require(read_json(directory, "pending.json") == after, "journal changed")
    current = read_json(directory, "receipt.json")
    require(current in (before, after), "ambiguous receipt generation")
    backup(directory, after)  # Verify the prior receipt and saved bytes before every recovery.
    present = TARGET in os.listdir(parent)
    entries = os.listdir(tx)
    captured = "captured" in entries
    staged = "stage" in entries
    withdrawn = "withdrawn" in entries
    if withdrawn:
        require(not staged and current == before, "ambiguous withdrawal")
        verify_file(tx, "withdrawn", after)
    if current == after:
        require(not staged, "unexpected stage after commit")
        verify_file(parent, TARGET, after)
        verify_file(tx, "captured", before)
        return "finalize committed receipt"
    # A missing destination alone cannot distinguish capture from a later deletion.
    if not captured or not present or withdrawn:
        require(staged != withdrawn, "missing or ambiguous publication evidence")
        if staged:
            verify_file(tx, "stage", after)
    if not captured:
        verify_file(parent, TARGET, before)
        return "abort unchanged transaction"
    if not present:
        require("captured.linking" not in entries and
                (withdrawn or "stage.linking" not in entries),
                "destination absent after link attempt, inspect manually")
        verify_file(tx, "captured", before)
        return "restore missing file"
    # A crash can leave both names of an exclusive hard-link publication.
    target = os.stat(TARGET, dir_fd=parent, follow_symlinks=False)
    for name, record in (("captured", before), ("stage", after)):
        if name in os.listdir(tx) and os.path.samestat(
                target, os.stat(name, dir_fd=tx, follow_symlinks=False)):
            verify_file(parent, TARGET, record, links=2)
            if name == "captured":
                require(staged != withdrawn, "ambiguous restore evidence")
                if staged:
                    verify_file(tx, "stage", after)
                return "finish interrupted restore"
            verify_file(tx, "captured", before)
            return "undo partial publication"
    require(not staged and not withdrawn, "ambiguous publication")
    verify_file(tx, "captured", before)
    verify_file(parent, TARGET, after)
    return "undo uncommitted publication"


def recover(directory, parent, project, confirmation):
    after = read_json(directory, "pending.json")
    validate_receipt(after, project, NAMES, live=False)
    txid = transaction_id(after)
    with child_directory(directory, txid) as tx:
        before = read_json(tx, "before.json")
        validate_receipt(before, project, NAMES, live=False)
        require(before["revision"] == after["transaction"]["prior"], "journal mismatch")
        action = recovery_state(directory, tx, parent, project, before, after)
        token = fingerprint(["recover", action, after["revision"]])
        print(f"Recovery for {str(project)!r}  {MANAGED}  {txid}: {action}")
        if confirmation is None:
            print(f"Repeat with --confirm {token}")
            return
        require(confirmation == token, "recovery changed or confirmation invalid")
        require(recovery_state(directory, tx, parent, project, before, after) == action,
                "recovery state changed")
        if action == "finish interrupted restore":
            os.unlink("captured", dir_fd=tx)
        if action == "undo partial publication":
            os.unlink("stage", dir_fd=tx)
        if action.startswith("undo"):
            require("withdrawn" not in os.listdir(tx), "preserve ambiguous transaction")
            os.rename(TARGET, "withdrawn", src_dir_fd=parent, dst_dir_fd=tx)
            os.fsync(tx)
            os.fsync(parent)
            verify_file(tx, "withdrawn", after)
        if action.startswith("undo") or action == "restore missing file":
            verify_file(tx, "captured", before)
            publish(tx, "captured", parent)
        os.fsync(tx)
        final = action if action == "finalize committed receipt" else "abort unchanged transaction"
        require(recovery_state(directory, tx, parent, project, before, after) == final,
                "recovery evidence changed")
        os.unlink("pending.json", dir_fd=directory)
        os.fsync(directory)
    print(f"Recovery complete  {txid}")


def mutate(project, action, confirmation):
    with state_directory(project, False, lock=True) as directory, destination(project) as parent:
        validate_state(directory, recovery=True)
        if "pending.json" in os.listdir(directory):
            require(action == "rollback", "interrupted transaction requires rollback preview")
            return recover(directory, parent, project, confirmation)
        change = reviewed_change(directory, parent, project, action)
        if change is None:
            print("no change")
            return
        record, original, data, token = change
        print(f"{action}  {str(project)!r}  {MANAGED}")
        print(f"SHA-256  {sha256(original).hexdigest()} -> {sha256(data).hexdigest()}")
        if confirmation is None:
            print(f"Repeat with --confirm {token}")
            return
        require(confirmation == token, "proposal changed or confirmation invalid")
        try:
            commit_change(directory, parent, project, action, change)
        except (OSError, ValueError, subprocess.SubprocessError):
            # Repair only a verified gap. Never displace an intervening save.
            if "pending.json" in os.listdir(directory) and TARGET not in os.listdir(parent):
                pending = read_json(directory, "pending.json")
                with child_directory(directory, transaction_id(pending)) as tx:
                    before = change[0]
                    if recovery_state(directory, tx, parent, project, before, pending) == "restore missing file":
                        publish(tx, "captured", parent)
                        verify_file(parent, TARGET, before)
            raise GuidanceError("operation stopped, inspect state with rollback before retrying") from None


def link_status():
    code = 0
    profile = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    for skill in REFERENCES:
        link = profile / "skills" / skill
        try:
            valid = link.is_symlink() and link.samefile(ROOT / "skills" / skill)
        except OSError:
            valid = False
        if not valid:
            print(f"invalid link  {skill}")
            code = 2
    return code


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("command", choices=["check", "plan", "adopt", "apply", "rollback"])
    parser.add_argument("project", type=Path)
    parser.add_argument("--baseline", type=Path, help="trusted prior JSON snapshot")
    parser.add_argument("--sha256", help="independently recorded snapshot digest")
    parser.add_argument("--receipt", action="store_true", help="use private project receipt")
    parser.add_argument("--fresh-review", action="store_true",
                        help="adopt from an explicitly reviewed current inventory")
    parser.add_argument("--created", type=Path)
    parser.add_argument("--created-sha256")
    parser.add_argument("--manage", choices=[MANAGED])
    parser.add_argument("--confirm")
    args = parser.parse_args()
    if args.fresh_review and (args.command != "adopt" or args.created is not None
                              or args.created_sha256 is not None):
        parser.error("--fresh-review is for adoption without historical creation evidence")
    if args.receipt and (args.command == "adopt" or args.baseline or args.sha256 is not None):
        parser.error("--receipt is only for check/plan without external evidence")
    writing = args.command in ("apply", "rollback")
    if writing and (args.receipt or args.baseline or args.sha256 is not None):
        parser.error("apply and rollback use private receipts only")
    if not writing and args.command != "adopt" and args.confirm is not None:
        parser.error("confirmation requires a mutation command")
    if args.command != "adopt" and any(v is not None for v in
                                      (args.manage, args.created, args.created_sha256)):
        parser.error("adoption arguments require adopt")
    if os.name != "posix":
        parser.error("safe path checks require POSIX")
    if not args.project.is_dir() or args.project.is_symlink():
        parser.error("invalid project root")
    project = args.project.resolve()
    if args.project.absolute() != project:
        parser.error("use the physical project root without links or parent traversal")
    try:
        files = {} if args.command == "rollback" else desired_files()
    except (OSError, ValueError):
        parser.error("missing, empty or unsafe guidance source")
    try:
        if args.receipt:
            prior, provenance = receipt_baseline(project, files.keys())
        elif args.command in ("check", "plan"):
            prior, provenance = load_baseline(args.baseline, args.sha256, files.keys(), project)
    except GuidanceError as error:
        parser.error(str(error))
    except (OSError, ValueError, TypeError, KeyError, RecursionError, subprocess.SubprocessError):
        if args.receipt:
            parser.error("invalid or unavailable project receipt")
        parser.error("invalid baseline or SHA-256 digest")
    code = 0 if args.command == "rollback" else link_status()
    if writing:
        if code:
            return code
        try:
            mutate(project, args.command, args.confirm)
        except GuidanceError as error:
            parser.error(str(error))
        except (OSError, ValueError, TypeError, KeyError, RecursionError, subprocess.SubprocessError):
            parser.error("operation blocked, inspect receipt, lock and transaction state")
        return 0
    if args.command == "adopt":
        if code:
            return code
        try:
            adopt(args, project, files)
        except GuidanceError as error:
            parser.error(str(error))
        except BlockingIOError:
            parser.error("project state is busy")
        except (OSError, ValueError, TypeError, KeyError, RecursionError, subprocess.SubprocessError):
            parser.error("adoption blocked: verify Git root, evidence, confirmation and private state")
        return 0
    rows = []
    for name, desired in files.items():
        actual = None
        try:
            actual = sha256(read_file(args.project / name)).hexdigest()
            status = classify(actual, desired, prior.get(name))
            if args.receipt and actual != prior[name]:
                status = "locally changed"
        except FileNotFoundError:
            status = "missing"
        except (OSError, ValueError):
            status = "unsafe"
        rows.append((name, status, actual, desired))
        code = max(code, {"current": 0, "missing": 1, "stale": 1}.get(status, 2))
    if args.command == "plan":
        # A previously recorded file may have been deliberately deleted.
        if any(status == "missing" and name in prior for name, status, _, _ in rows):
            code = 2
        show_plan(project, provenance, rows, code == 2, MANAGED if args.receipt else None)
    else:
        for name, status, _, _ in rows:
            print(f"{status}  {name}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
