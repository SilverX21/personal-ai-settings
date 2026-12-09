# 0010 — Python for legacy installer apply

**Status:** Accepted (2026-12-09)

## Context

If the destination becomes a directory after the installer checks it, `ln -s`
can create a link inside that directory. The GNU `ln -T` option is unavailable
in the macOS version of `ln`. A parent directory swapped for a symlink mid-run
would also redirect the link.

## Decision

Keep [`install.sh`](../../install.sh) in Bash. Explicit `--apply` requires a
`python3` that supports `-I -S`, directory-relative `os.symlink`, and
`O_NOFOLLOW`. Without such a `python3`, `--apply` stops before any change (exit
2); it never falls back to `ln -s`. Preview works without Python.

## Alternatives considered

- Use `ln -s` after another existence check, or per-platform `ln` flags. A
  directory can still appear after any check, and macOS `ln` has no `-T`.
- **Fall back to `ln -s` when Python is missing.** Rejected: silently restores the
  race ([ADR 0003](0003-installation-modes-and-unmanaged-components.md), rule 2).
- **Rewrite the installer in Python.** Rejected: Phase 3 replaces it;
  disproportionate for a temporary script.

## Rationale

Python's standard library lets the installer create the link at the exact name
relative to an open parent directory. The call fails if that name already exists.
Python 3 is already a repository prerequisite ([ADR 0008](0008-management-tooling.md));
this extends it to `--apply` only. Any `python3` that passes the probe works; the
3.11 floor applies to `tools/` only.

## Consequences

- The requirement applies to the POSIX legacy installer until Phase 3 replaces it.
  See the [installer trust assumptions](../../tools/README.md#legacy-installer).
