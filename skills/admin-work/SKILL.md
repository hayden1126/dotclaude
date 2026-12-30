---
name: admin-work
description: Use before giving anyone manual steps, a script or a guide for work only a person can do, such as making, moving, replacing or saving a key or token, changing a setting on a dashboard, setting up or connecting an account, inviting people, billing, or DNS. Also when asked for "steps for" a service or "where do I run this", when a task stops on a key, login or setting the user has to provide, and for a guide someone else's Claude will follow. Not for app code that handles keys, or for a deploy, merge or migration, which have their own runbooks.
---

# Admin work

The person starts it, a script does it, and Claude never sees a key.

## First, make it smaller

1. **Can the step go away?** In this order: a release or workflow does it, a pull request the person approves, one script they start, clicks on a site. Or a teammate who already has the access.
2. **Look up every value** in the repo, the docs, the request and earlier sessions. Leave no blank. Ask for the rest in one question.
3. **Check who can do it.** Name the role the page or tool needs and confirm the person has it.
4. **Know where they sit.** Over SSH, clipboard tools and opened browsers act on the wrong computer.

## Keys

- Never ask for, print or read a password, key, token or recovery code. Names, titles and usernames are fine. No session runs a password manager's tool (dotclaude `docs/delegation.md`, "Password managers").
- The person runs a key script in a terminal outside Claude and outside tmux, never with `!`. (Whether that is enough under WSL is untested.)
- A key goes from tool to tool on stdin, or in `env` for a tool that takes its login no other way. Never a file, an argument or the output.
- A new key is saved in the password manager before anything uses it. The script names the account and vault, and stops if a different account is signed in: people have a work and a personal one in the same app.
- The person enters a value once per job, not once per step.
- The old key goes off only after the new one is proven everywhere it is used, and only when the person types the word for it. Without that proof it stays on, with a date and how to remove it.

## Two commands or more, or any key: one script

Copy `template/job.py` (beside this file) and fill in the part above its "Fixed part" line. That fixed part checks first, lists the changes, waits for Enter, reads each change back, skips what is done on a rerun, stops at the first mismatch with what to do about it, and cleans up on Ctrl+C.

- A step's `check` compares with the value that was set, and so does an account check. "It answered something" proves nothing. Where a secret can't be read back, keep the key's name beside it (a variable) and check that.
- One change per step. A step that changes two places and checks one is skipped half-done on a rerun.
- Mark every call that prints a key: `key=True`, or `key=lambda out: json.loads(out)["key"]` when it is a part of the answer.
- Give a tool's own "not found" words as `absent`, so a refused call doesn't pass for one.
- Register a sign-out with `job.at_end` before the sign-in. One that shows a link or a code goes through `job.sign_in`. A stronger login than usual gets its own config folder from `job.folder()`.
- A key only a website can make: `job.ask_key` takes it once, hidden.

Write a fake for each tool it calls, and a `seed` that sets how things are before the job (see `template/fakes/`). Then run:

```
~/.claude/skills/admin-work/scripts/admin-kit try job.py --fakes fakes
~/.claude/skills/admin-work/scripts/admin-kit paste job.py --fakes fakes
```

`try` runs it about 40 ways on the fakes. `paste` does that too, then prints the block to hand over, which runs only if it arrives whole. It works in bash and zsh, not PowerShell, and warns when it is too long to copy out of a remote terminal. A pass shows the script's behaviour, not that the real tool acts like the fake: say so, and say which commands the tool's docs don't confirm.

A script kept in a repo runs from a merged commit, so nothing changes between the review and the run.

## Handing it over

- **Open with where:** the computer, the window, and the direct link or the folder. A value they already hold is named by where it is saved.
- **Say why** in a few words, above all for a delete.
- Then what they will see, what to press, and what to send back (never a key).
- **Clicks:** one message with the whole path. Start with the account and project the page must show. Say if a label may differ. Say before the click when a value shows only once, and where to save it.
- **When the plan changes, send the full list again** from the start, installs included, with what is done marked. Never only the difference. With the Tray on, the list is one item there: edit it, and the reply names it.
- Something that ends (a token, a trial) gets a reminder that reaches more than one person.

For a guide that someone else's Claude will follow, read `references/guide.md`.
