# 0001 — Repository audience

**Status:** Accepted

## Context

The repository holds skills, agents, rules, presets and tooling for the owner's
professional and personal workflows. Some components (a skill, a preset) are useful to
other people, but the repository itself is not a product.

## Decision

The repository is personal-first. Individual components may be shared with other
users. There is no public package registry, multi-tenant platform or enterprise
distribution system.

## Alternatives considered

- **Public, versioned distribution of the whole repository.** Rejected: no demonstrated
  audience, and it would force release management on a personal setup.
- **Strictly private, nothing shareable.** Rejected: the owner already shares single
  components.

## Rationale

Designing for the actual audience keeps the tooling small. Shareability is achieved by
making components self-contained ([0002](0002-component-independence-and-domain-ownership.md)),
not by building distribution infrastructure.

## Consequences

- Machine-specific or personal components (for example `travel-partner`) are allowed,
  as long as their external requirements are declared.
- Tooling targets one owner's machines; multi-user concerns are out of scope.
