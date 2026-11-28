# 0006 — Universal and domain-specific safety hooks

**Status:** Accepted (implementation language open)

## Context

`skills/dotnet-master/scripts/guard.sh` mixes universal rules (block recursive deletes
of root-like paths, force-pushes to `main`/`master`, access to secret-bearing files)
with .NET-specific ones (ask before `dotnet ef database update` against a remote
database). So universal rules exist only while the .NET plugin is enabled, and then run
in every repository. The hooks also exit successfully without `jq`, and Claude Code
treats a hook that fails to start as non-blocking: the guard can be silently inactive.

## Decision

1. Universal safety behavior is separated from domain-specific behavior.
2. Universal safety becomes an **independent component**. Retired mods (for example
   `secret-shield` or `test-guard`) are **not** restored; the new component is designed
   from the current requirements.
3. Domain-specific hooks activate only when their technology or context is detected.
4. A missing optional dependency must not silently disable an essential safety rule.
5. The hooks' implementation language is an **open decision**, not settled here.

## Alternatives considered

- **Keep universal rules inside dotnet-master.** Rejected: safety would depend on an
  unrelated domain plugin.
- **Rely only on third-party guard skills.** Rejected as the sole mechanism: coverage
  would depend on components the repository does not own.

## Rationale

Safety rules change for different reasons than .NET conventions, and must hold in
every repository.

## Consequences

- Existing hooks stay unchanged until the safety component is built.
- The hook language must be decided before that work starts.
