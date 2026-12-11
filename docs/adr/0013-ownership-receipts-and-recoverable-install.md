# 0013 — Ownership receipts and recoverable install (Phase 3A)

**Status:** Accepted (owner, 2026-12-10: Phase 3 plan and its six recommendations approved)

## Context

[ADR 0003](0003-installation-modes-and-unmanaged-components.md) forbids replacing or
removing anything whose ownership is not established, and the roadmap requires proof of
ownership and a way to undo a change before any tool changes a live installation. Phase 3
delivers this in three slices: 3A (ownership and a recoverable install into a vacant
slot), 3B (update, uninstall, backup and restore) and 3C (explicit adoption and installer
replacement). This record covers 3A.

## Decision

1. **Scope.** `manage.py install {skill,agent} NAME --mode {copy,symlink}` installs one
   repository component into a vacant slot below the configuration root.
   `manage.py recover` finishes or rolls back an interrupted install. `manage.py rebind`
   moves the profile's state binding (item 6). All three commands preview by default and
   change nothing without `--apply`. The mode is required and
   is never converted or substituted.
2. **Authority.** Only a committed, versioned receipt in the profile's state document
   makes a component managed. The receipt records the bound provider profile (key and
   canonical configuration root), the component key, the derived
   destination, the mode, the object's filesystem identity, the fingerprint (copy) or
   link text and source fingerprint (symlink), and the operation provenance.
   Destinations are derived from the key, never read as paths. Identity and fingerprint
   are checks against the receipt, not proof of ownership. Matching objects without a receipt
   stay unmanaged, and corrupt or unsupported state fails closed.
3. **Strict inventory.** Copy fingerprints hash every entry: relative paths, types, raw
   bytes, empty directories and the owner-executable bit. Links, reparse points,
   hard-linked or special files, unreadable or oversized entries and entries changed
   mid-read are refused. "Changed mid-read" means a different identity at open, or a
   different size, mtime or (POSIX) ctime after hashing. A same-size edit inside one
   timestamp tick is not detectable; the staged copy is re-verified before publication. The same function checks the source, the staged copy and the
   installed copy. The diagnostic comparison used by `status` never authorizes a write.
4. **Publication.** Objects are staged in the state directory on the destination
   filesystem. Before publishing, the tool records intent and rechecks the destination,
   native ownership and the install directory. It publishes with a rename that refuses
   any existing name: `renameatx_np(RENAME_EXCL)` on macOS and
   `renameat2(RENAME_NOREPLACE)` on Linux. Calls are made relative to pinned `O_NOFOLLOW`
   directory descriptors, after the rename is probed on that filesystem. The receipt is
   committed in one atomic state write after the result is verified.
5. **Recovery.** A single pending transaction (phases `staging`, `intent`,
   `rolling-back`, `removing` and `committed`) and the observed identities decide the action.
   Before the commit, an install rolls back only when the journal and disk agree. After
   the commit, recovery keeps the object and receipt and removes only transaction
   leftovers. Anything unattributable is preserved, the pending record is kept, and the
   operation ID and locations are reported. A created `skills/` or `agents/` directory
   is never removed.
6. **Coordination.** The profile is the configuration root's filesystem identity, so
   aliases share it. A non-blocking, kernel-held lock per profile and a binding to one
   state directory both live in a stable per-user coordination directory. It is derived
   from the account's home in the password database and never follows `$HOME`,
   `--state-dir`, `--repo` or `XDG_STATE_HOME`. The lock file is never deleted. Every
   writer also locks the configuration root directory itself (read-only open, kernel
   `flock`, nothing written), so writers using different coordination directories still
   exclude each other. The `PERSONAL_AI_SETTINGS_COORD_DIR` override is a test-only seam
   (owner decision 2026-12-10, option A). After a crash, a writer using a different
   override does not see the pending record. The vacant-slot rule and recovery's identity
   checks prevent overwrite or loss, but not disagreement about what is managed.
   The binding is written only when an apply is about to write, after preflight and the
   same-filesystem check pass, so a blocked first apply pins nothing. `manage.py rebind`
   (preview by default) moves it to another state directory, but only while the bound
   state holds no receipts and no pending transaction. Moving only the native directory
   is always allowed. Read-only commands read the binding but never lock or create
   anything.
7. **Platforms.** Writes are enabled only on platforms whose write path has passed the
   acceptance suite (`fsops.VALIDATED_WRITE_PLATFORMS`): macOS (local runs) and Linux
   (CI run 48763656176 on 2026-12-11, Python 3.11 and 3.15, with the test-only
   `PERSONAL_AI_SETTINGS_VALIDATE_WRITES=1` that collected the evidence). Any other
   platform stays disabled until it has the same evidence. The Windows write path (staging
   copy, state writes, guarded publication) is not implemented in 3A, and `install
   --apply` and `recover --apply` refuse there with a clear reason. The building blocks
   it needs exist and are tested on Windows: a directory-handle guard against
   substitution, the kernel lock, reparse-point rejection and exclusive `os.rename`.
   Implementing that path and enabling it needs evidence from a Windows host. Windows
   junction creation stays deferred.

## Alternatives considered

- **Check, then `os.rename` or `os.replace`.** Rejected: a directory or dangling link
  can appear between the check and the rename, and `os.replace` overwrites.
- **Lock or state under `--state-dir`.** Rejected: two checkouts or overrides would
  lock different files and could hide each other's pending work.
- **Roll forward a published but uncommitted install.** Rejected: a failed operation
  must never end with a success receipt; the owner can simply install again.
- **Enable Windows writes on the strength of POSIX evidence.** Rejected: Windows
  resolves paths differently, and the guard needs evidence from a Windows host.

## Rationale

Every write needs an owner-visible preview, ownership proven by a receipt and a known
way back. Exclusive publication and the strict inventory remove check-then-act windows
instead of narrowing them.

## Consequences

- `status` reports managed components (intact, drift, missing, conflict), symlink source
  drift, pending transactions and state problems, using an atomic snapshot.
- The acceptance target is process interruption. Durability after a system crash is not
  claimed. Local filesystems only, with the state directory on the same filesystem as
  the configuration root.
- Retry is a no-op only when the request matches the receipt (mode, and link text or
  copy fingerprint); another checkout or a changed source is an update and blocks in 3A.
- Tool-owned directories (state, coordination, native) must not overlap provider
  directories in either direction. One rule is applied before the binding is written and
  again when it is read.
- An install directory created by an install stays, empty, after a rollback.
- An unknown account home leaves the coordination directory unknown: reporting still
  works and every write is blocked.
- The legacy `install.sh` remains until 3C. Update, uninstall, backup and restore are
  3B, still proposals in the [roadmap](../roadmap.md).
