---
name: steps
description: Turn any task into a numbered, step-by-step guide that is easy to follow. Use when the user types /steps, asks for step-by-step instructions, or asks how to do something they will carry out themselves.
disable-model-invocation: true
---

Write a step-by-step guide for the task I gave you (the text after "/steps", or my request).
## 1. Work out the task

1. If I gave no task, take the task from this conversation: the last thing I asked, or the last instructions or plan you gave me.
2. If it is still unclear, ask me one short question and stop. Do not guess.
3. Work out where I start, what "done" looks like, and what I need first (accounts, tools, files, passwords, time).
4. Check the facts before you write: read the relevant files, docs, or command help. Never invent a command, menu name, path, or setting.

## 2. Write the guide

The task can be anything: terminal commands, a website or app, a setting, an account, a form, a document, or a real-world job.

1. First line: one sentence saying what the guide does and how long it takes.
2. Group the steps into parts with short labels: **Part A: <name>**, **Part B: <name>**, ...
3. Number the steps across all parts (1, 2, 3, ...), so I can say "I'm stuck at step 7".
4. One action per step. Start with a verb: "Open", "Click", "Type", "Run", "Check".
5. Commands:
   - One command per line, in a code block or inline code.
   - Keep each line short enough not to wrap in a terminal. Put long hosts, paths, or URLs in shell variables first.
   - Say "paste one line at a time" when lines depend on each other.
   - Say where to run it (which app, which folder) and whether Claude Code's `!` prompt works. Password prompts need a normal terminal.
6. Apps and websites: give the exact button, menu, and field names in **bold**, in the order I see them, for example **Settings** > **Security** > **Add**.
7. After a step that can fail, add:
   - the expected result (exact text when possible);
   - what to do if it fails: stop, or the fix.
8. Put a warning right before any step that deletes, overwrites, pays, sends, or publishes something, or that cannot be undone.
9. Never show secrets. Use placeholders such as `<your password>`, and say where to get the real value.

## 3. End

1. **Done when:** one line I can check to know it worked.
2. **Your next action:** one concrete thing for me to do or send back to you, for example "paste the output of step 12".

Keep it short. No intro, no recap, no filler.
