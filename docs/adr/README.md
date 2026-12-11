# Architecture Decision Records

Decisions about how this repository is built, installed and maintained. One file per
decision (or per tightly related group), numbered in order. Numbers are never reused.

## Status values

| Status | Meaning |
|---|---|
| Accepted | Approved by the owner. Implementation must follow it. |
| Proposed | Not used for new files: proposals live in the roadmap (see below). |
| Deferred | Explicitly postponed until a demonstrated need exists. |
| Superseded by NNNN | Replaced. Kept for history. |

Only **Accepted** records describe established architecture. Proposals and deferred
items live in [`../roadmap.md`](../roadmap.md) until the owner accepts them.

**Decision (owner, 2026-11-28):** proposals stay in the roadmap; no Proposed ADR files
are written. A record is created when the owner accepts a decision (or supersedes one).
Why: one place to review open work, and `adr/` holds only binding architecture. This
replaces the earlier plan of numbered Proposed records (0009–0016).

## Format

Each record has: Status · Context · Decision · Alternatives considered · Rationale ·
Consequences. Keep it as short as the decision allows. Record the *why*; link to code
instead of restating it.

## Index

| # | Title | Status |
|---|---|---|
| [0001](0001-repository-audience.md) | Repository audience | Accepted |
| [0002](0002-component-independence-and-domain-ownership.md) | Component independence and domain ownership | Accepted |
| [0003](0003-installation-modes-and-unmanaged-components.md) | Installation modes and unmanaged components | Accepted |
| [0004](0004-third-party-lifecycle.md) | Third-party lifecycle through native managers | Accepted |
| [0005](0005-reference-freshness.md) | Reference freshness | Accepted |
| [0006](0006-safety-hooks.md) | Universal and domain-specific safety hooks | Accepted (hook language open) |
| [0007](0007-platform-support-and-ci.md) | Platform support and CI | Superseded by 0012 |
| [0008](0008-management-tooling.md) | Management tooling and state directory | Accepted |
| [0009](0009-live-dotnet-master-v1-retained.md) | Live dotnet-master v1 retained until reconciliation | Accepted |
| [0010](0010-python-for-legacy-installer-apply.md) | Python for legacy installer apply | Accepted |
| [0011](0011-symlinked-install-directories-are-conflicts.md) | Symlinked skills/ and agents/ are conflicts | Accepted |
| [0012](0012-platform-support-without-hosted-macos-ci.md) | Platform support without hosted macOS CI | Accepted |
| [0013](0013-ownership-receipts-and-recoverable-install.md) | Ownership receipts and recoverable install (Phase 3A) | Accepted |
