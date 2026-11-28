# 0002 — Component independence and domain ownership

**Status:** Accepted

## Context

First-party skills cover unrelated domains (AWS, Azure, Terraform, .NET, planning,
travel). Several hold look-alike scripts (`validate_skill.py`, `reference-freshness.py`)
that check different, domain-specific contracts. A user may want one skill alone.

## Decision

1. Each skill is self-contained and independently installable: with the whole
   repository, alone, in any compatible combination, next to third-party components,
   and without keeping access to this repository.
2. A skill must not require unrelated components. Required dependencies are bundled or
   resolved through a documented mechanism; optional integrations degrade gracefully.
3. Domain-specific scripts, validation rules, references, agents and conventions stay
   inside their skill. Similar-looking code is not consolidated for that reason alone.
4. Only genuinely domain-independent functionality is considered for sharing.
   Repository-level orchestration is preferred over mandatory shared runtime libraries.

## Alternatives considered

- **Shared runtime library for validators and freshness checks.** Rejected: a hidden
  dependency in every skill, which then breaks when copied alone.
- **One canonical script synced into each skill.** Not adopted: domains change for
  different reasons; tests can enforce consistency instead.

## Rationale

Intentional duplication beats coupling unrelated domains; a skill copied alone just works.

## Consequences

- Duplicated code is acceptable when it preserves independence. Repository tooling may
  read and run components; components never depend on it.
- Known violation: `plan-master` depends on the root `agents/` folder. The fix is
  planned in [`../roadmap.md`](../roadmap.md).
