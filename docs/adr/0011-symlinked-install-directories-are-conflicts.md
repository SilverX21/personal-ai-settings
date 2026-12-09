# 0011 — Symlinked skills/ and agents/ are conflicts

**Status:** Accepted (2026-12-09)

## Context

`install.sh` links into `skills/` and `agents/` below the Claude configuration root.
Before Phase 1.1 a symlink there was followed silently, so `--apply` wrote links into
whatever directory it pointed to. The root itself is trusted as given, because
dotfiles setups and platform aliases (`/var` on macOS) legitimately use links there.
The Phase 1.1 review asked whether a symlinked `skills/` or `agents/` should be
trusted the same way.

## Decision

1. The configuration root and its ancestors stay trusted, links included.
2. `skills/` and `agents/` must be real directories. A symlink (live or dangling) or
   a file there is reported as a conflict, and only that section is skipped.
3. The installer never follows, replaces or repairs such a link.

## Alternatives considered

- **Trust them like the root.** Rejected: the link target is outside what the
  owner configured, so links land in an unchecked place.
- **Follow them only when the target is inside the root.** Rejected: more rules
  for a temporary installer, and a link can change between check and use.
- **Replace the link with a real directory.** Rejected: replacing anything breaks
  [ADR 0003](0003-installation-modes-and-unmanaged-components.md), rule 4.

## Rationale

One trusted location, set by the owner, is easy to state and test. Anything the
installer creates links into must be what it appears to be.

## Consequences

- Setups that symlink `skills/` or `agents/` get a conflict, not links, for that
  section; the owner's live directories are real, so nothing changes for them.
- Applies to the legacy installer until Phase 3 ([trust assumptions](../../tools/README.md#legacy-installer)).
