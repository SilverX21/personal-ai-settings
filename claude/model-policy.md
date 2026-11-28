# Model policy

Claude Code adapter. Kernel rules do not assign models.

---

**Default: Claude Sonnet 5.5** (`claude-sonnet-5-5`). Set in `config/settings.json`.
Never switch the default to a newer model on your own — ask first.

Approved for agents and skills, no need to ask:

- **Claude Sonnet 5.5** (`claude-sonnet-5-5`) — default
- **Claude Haiku 5.5** (`claude-haiku-5-5`) — cheap read-only work (context gathering)
- **Grok 4.6**
- **GPT-5.6 Terra**
- **GPT-5.6 Luna**

**Opt-in only — use exclusively when explicitly asked:** Claude Opus 5.5
(`claude-opus-5-5`), GPT-5.6 Sol. Never "upgrade" an agent to one of these because a
task looks hard.

Platform limit: Claude Code subagents accept only Anthropic models in their
`model:` frontmatter — an alias, a full ID, or `inherit`. Grok and the GPT variants
cannot be assigned there, so Claude Code agents default to `claude-sonnet-5-5`. Use
full IDs, not aliases, so the choice doesn't shift when an alias is redefined.

## Keeping it current

When Anthropic ships a new model, update this file and every `model:` line in
`agents/` and `skills/*/agents/` in one change:

```sh
grep -rn "^model:" agents skills
```

Propose the bump to Nuno; don't apply it unasked.
