# 0003 — Installation modes and unmanaged components

**Status:** Accepted

## Context

`install.sh` historically symlinked every skill and agent into `~/.claude` and moved
anything already there into a backup folder. On the owner's machine several installed
skills are real directories that differ from the repository (live `dotnet-master` is
v1.0.0, the repository holds v2.0.0). Replacing them silently would change live behavior.

## Decision

1. Support two installation modes:
   - **Symlink**: repository changes apply immediately. Preferred on the owner's Mac.
   - **Copy**: independent, portable and reproducible.
2. Never fall back silently from one mode to the other. If a mode is unavailable (for
   example symlinks on Windows without the privilege), the operation fails clearly.
3. Windows directory junctions are **deferred**. Existing junctions and other reparse
   points must still be detected and never treated as ordinary directories.
4. Components whose ownership is not established are reported, never adopted, replaced
   or removed automatically. Matching names or content, or a symlink into this
   repository, do not establish ownership.

## Alternatives considered

- **Symlink only.** Rejected: not portable, not reproducible without the repository.
- **Automatic fallback from symlink to copy.** Rejected: hides a behavior change.
- **Adopt by moving existing directories to a backup.** Deferred: needs ownership tooling.

## Rationale

The tooling must never be why a working live setup breaks. Reporting is always safe;
replacing is safe only once ownership can be proven and undone.

## Consequences

- Until ownership tooling exists, the legacy installer only links where nothing exists
  and reports every conflict. Ownership is "unknown" unless a native registry lists it.
