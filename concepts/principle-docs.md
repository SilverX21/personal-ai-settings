# Principle docs

Three short documents that tell people and AI how this product decides things.

| Document | Answers | Template |
| --- | --- | --- |
| `PRODUCT.md` | Who is it for, what does success look like, what will we not build? | [template](templates/PRODUCT.md) |
| `DESIGN.md` | How should it look, read and behave? | [template](templates/DESIGN.md) |
| `SECURITY.md` | What do we protect, from whom, and which risks do we accept? | [template](templates/SECURITY.md) |

Without them, AI falls back on generic assumptions. A missing threat model is the costly one: reviews
flag risks you already accepted and can miss the boundary that matters most.

## Set them up

Shortcut: the [`principle-docs`](../skills/principle-docs/SKILL.md) skill (`/principle-docs`) follows these steps.

1. **Look first.** The content often exists under other names (ADRs, wiki, auth docs). Link to it; don't copy it.
2. **Draft from evidence.** Check each claim against the code. Mark what you could not check as "not verified".
   Leave decisions that belong to the owner as open questions.
3. **Show the draft before saving.** Accepted risks need a person's yes; AI never accepts one.
4. **Point to them** from `AGENTS.md` or `CLAUDE.md`. A document nothing points to does not get read:

   ```markdown
   | Read | Before |
   |---|---|
   | `PRODUCT.md` | Adding or changing what a feature does |
   | `DESIGN.md` | Any UI change |
   | `docs/SECURITY.md` | Touching auth, data access, secrets, outbound calls or public routes; any security review |
   ```

   Use a table like this, not `@` imports: imports load all three in every session.
5. **Check it works.** In a new session, ask for a small UI change and a small auth change. The matching document
   should be opened without you naming it.

## Keep them useful

- One or two pages each. Details stay in the documents they link to.
- Put them where the project already keeps docs. Follow its naming and its docs index.
- Update them in the same change that alters a boundary, a principle or an accepted risk.
- In a public repo, leave out unfixed weaknesses. Track those privately.
