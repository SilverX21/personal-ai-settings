# 0009 — Live dotnet-master v1 retained until reconciliation

**Status:** Accepted

## Context

The live `~/.claude/skills/dotnet-master` is a real directory holding v1.0.0. The
repository holds v2.0.0. v2 is larger and reorganized; v1 contains reference material
(for example a .NET CLI cheat sheet and concurrency and multi-tenancy notes) that may
not have been carried into v2. The two hook script sets also differ.

## Decision

Keep the live v1 installation unchanged until v1 and v2 have been reconciled and the
owner approves the result.

## Alternatives considered

- **Adopt v2 now.** Rejected: v1-only knowledge could be lost.
- **Keep v1 permanently.** Rejected: v2 holds the owner's newer standards.

## Rationale

The newer version is not assumed to contain everything valuable from the older one.

## Consequences

- Tooling reports the divergence and must not replace the live directory.
- Reconciliation is scheduled work (see [`../roadmap.md`](../roadmap.md)).
