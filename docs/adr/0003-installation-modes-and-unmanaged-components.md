# 0003 — Installation modes and unmanaged components

**Status:** Accepted

## Context

`install.sh` historically symlinked every skill and agent into `~/.claude` and moved
anything already there into a backup folder. On the owner's machine several installed
skills are real directories whose content differs from the repository (for example the
live `dotnet-master` is v1.0.0 while the repository holds v2.0.0). Replacing them
silently would change live behavior.

## Decision

1. Support two installation modes:
   - **Symlink** — repository changes are available immediately. Preferred for active
     development on the owner's Mac.
   - **Copy** — independent, portable and reproducible.
2. Never fall back silently from one mode to the other. If a mode is unavailable (for
   example symlinks on Windows without the required privilege), the operation fails with
   a clear message.
3. Windows directory junctions are **deferred**. Existing junctions and other reparse
   points must still be detected and never treated as ordinary directories.
4. Components whose ownership is not established are reported, never adopted, replaced
   or removed automatically. Matching names, matching content, or a symlink that points
   into this repository do not establish ownership.

## Alternatives considered

- **Symlink only.** Rejected: not portable, and not reproducible without the repository.
- **Automatic fallback from symlink to copy.** Rejected: hides a behavior change.
- **Adopt existing directories by moving them to a backup.** Deferred: adoption needs
  ownership records and recovery tooling that do not exist yet.

## Rationale

The tooling must never be the reason a working live setup breaks. Reporting is always
safe; replacing is only safe once ownership can be proven and undone.

## Consequences

- Until ownership tooling exists, the legacy installer only creates links where nothing
  exists and reports every conflict.
- Ownership in status reports is "unknown" unless a native registry lists the component.
