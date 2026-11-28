# 0002 — Component independence and domain ownership

**Status:** Accepted

## Context

First-party skills cover unrelated domains (AWS, Azure, Terraform, .NET, planning,
travel). Several contain scripts that look alike (`validate_skill.py`,
`reference-freshness.py`) but check different, domain-specific contracts. A user may
want one skill without the rest of the repository.

## Decision

1. Each skill is self-contained and independently installable. It can be installed as
   part of the whole repository, alone, in any compatible combination, next to
   third-party components, and without keeping access to this repository.
2. A skill must not require unrelated components. Required dependencies are explicitly
   identified and either bundled or resolved through a documented mechanism. Optional
   integrations degrade gracefully.
3. Domain-specific scripts, validation rules, references, agents and conventions stay
   inside their skill. Similar-looking code is not consolidated for that reason alone.
4. Only genuinely domain-independent functionality is considered for sharing.
   Repository-level orchestration is preferred over mandatory shared runtime libraries.

## Alternatives considered

- **Shared runtime library for validators and freshness checks.** Rejected: every skill
  would gain a hidden dependency and stop working when copied alone.
- **One canonical script copied into each skill by a sync step.** Not adopted: domains
  have different reasons to change; consistency can be enforced by tests instead.

## Rationale

Intentional duplication is cheaper than coupling unrelated domains. A skill that works
when copied alone is the simplest possible distribution model.

## Consequences

- Duplicated code is acceptable when it preserves independence.
- Repository-level tooling may read and run components; components must not depend on
  repository tooling.
- Known current violation: `plan-master` depends on agents in the root `agents/`
  folder. Fixing it is planned (see [`../roadmap.md`](../roadmap.md)).
