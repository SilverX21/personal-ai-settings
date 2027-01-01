---
name: principle-docs
description: Set up or refresh a project's PRODUCT.md, DESIGN.md and SECURITY.md (product principles, design principles, threat model) from its code and docs, and point AI instructions to them. Use when asked to create, draft or update any of these documents. Shows each draft before saving.
argument-hint: "[product] [design] [security]; default is whatever is missing"
---

Set up the project's principle docs, one at a time. Save nothing the user hasn't seen and approved.

Documents: $ARGUMENTS

## 1. Read the guide

`<skill>` is this skill's folder: `${CLAUDE_SKILL_DIR}`. If you still see a variable name there, use the folder that holds this SKILL.md.

The guide holds the rules for these documents. Follow it; this skill only adds the order of work. Read it through the shell, because the installed skill is a symlink:

```bash
cat "<skill>/../../concepts/principle-docs.md"
```

Templates are next to it: `concepts/templates/PRODUCT.md`, `DESIGN.md` and `SECURITY.md`. Read only the ones you need.

If reading them is blocked, ask for access and stop. Don't write the documents from memory.

## 2. See what exists

Search the project for each document, also under other names (ADRs, auth docs, brand or design-system docs, README sections), and for where AI instructions point to them.

Show one row per document: exists, partial or missing, where, and whether anything points to it. Then:

- **Documents named above:** do those.
- **None named:** do the missing ones, in the order product, design, security. Skip `DESIGN.md` when the project has no user interface, and say so.
- **One exists:** don't rewrite it. Propose only the changes the code or the user calls for, as a diff.
- **Nothing missing:** check the pointers (step 5) and stop.

## 3. Draft one document

1. Read the code and docs that decide its content. For `SECURITY.md`: entry points, authentication, authorization, data access, secrets, outbound calls. For `DESIGN.md`: tokens, shared components, a few real screens. For `PRODUCT.md`: README, specs, main flows.
2. When a document and the code disagree, trust the code and tell the user. Write rules as what must hold ("tokens must be hashed"), and state something as already true only if you saw it in the code.
3. Fill in the template. Link to details instead of copying them. Drop sections that would be empty.
4. Mark what you inferred with `(to confirm)`. Never invent users, goals, priorities or an accepted risk. A risk counts as accepted only when a document or the user says so; name the source. If its limits are broken or its "revisit when" is already met, it is no longer accepted: make it an open question. Any other weakness you find is reported to the user, not listed as accepted.

## 4. Show it and ask

Show the full draft in your reply. Below it, in this order:

- **Every other edit you will make** as a diff: the pointers and the docs index (step 5).
- **Questions only the owner can answer**, five at most, each with your best guess.
- **What you couldn't check**, and where docs and code disagree.
- **Weaknesses you found**, apart from the draft. If the repo is public or you can't tell, say they should be tracked privately.

Then stop and wait. After the answers, show what changed and ask for approval if it changed the meaning. Only then move to the next document.

## 5. Save and connect

Once a draft is approved:

1. Save it where the project keeps such docs. Clear every `(to confirm)` that was answered; move the rest to its open questions.
2. Add the pointer table from the guide to the project's AI instructions, only for documents that exist. If the project has several instruction files, edit the one the others import or are generated from.
3. Add it to the docs index, if there is one, and run the project's docs checks, if any.

Don't commit. Finish with what was saved, what is still open, and the test from the guide: a new session should open the right document without being told.
