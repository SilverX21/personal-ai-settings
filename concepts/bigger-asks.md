# Bigger asks

Say what you want and how you will know it is done. Leave the steps to the AI.

| Instead of | Ask for |
| --- | --- |
| "Run each test 5 times, list the failures, then ask me" | "Fix the root cause of our flaky tests. Use CI history to find them." |
| "Make this page faster" | "Make this page load in under 500 ms. Measure, change, repeat until it does." |
| "Fix this bug" | "Fix this bug and every other place with the same cause." |
| "Explain this module" | "Make an interactive page that shows how a request moves through this module." |

Fewer steps does not mean fewer limits. Always keep these, as in the [task skeleton](../prompts/templates.md):

- **Done when:** a command or a number that can fail.
- **Stop points:** push, deploy, migrations, deleting data, anything sent to other people.
- **Out of scope:** what not to touch.

When the result is wrong, ask what the AI could not see: a decision, a log, a tool. Fix that in the project's docs or
tools, not only in the next prompt. If a task was too hard, try it again with a newer model.
