---
name: ai-features
description: Use when adding an LLM call, giving a model tools (function calling, agent tools, an MCP server), writing a system prompt, or adding retrieval, however small the change.
---

# AI features

A tool the model can call runs whatever the model asks, and the model asks whatever the text it reads steers it to: a pasted email, a document, a web page, a user's message. Nothing in the diff shows that, and every test passes.

## Core rule: an action tool waits for the user, built by default and said in your reply

A tool that sends (email, SMS, a post, a message), pays (a charge, refund or transfer) or deletes doesn't act when the model calls it. It stores a pending action, and a separate request the user makes (a button in the app that calls a confirm route) carries it out, checked against the signed-in user. Put the send, payment or delete in that request's handler file, never in the file that defines the tool. Build that by default and say so in your reply. Never offer it as an option.

These are not that step:
- a flag the model sets, such as `confirmed: true`;
- a system prompt asking the model to confirm first;
- the user saying "yes" in the chat, which reaches the tool through the model.

A tool that only reads needs no confirm step.

Example reply line: "The refund tool records the refund as pending and shows it to you; Stripe is called only when you press Approve in the app, which checks that the refund is yours."

If `.claude/practices/ai-features.md` exists in the repo, read it first. Its repo rules win over the defaults here.

## The rest, by default

- Model-written SQL, HTML or code is untrusted input: run SQL read-only on data the user may see, escape HTML, never `eval` it.
- Tools look things up as the signed-in user, never by an id the model passes alone.
- No shell tool and no fetch-any-URL tool.
- Retrieval filters by user inside the query, not after it.
- Retrieved and pasted text goes in as data (a tool result or the user's turn), not in the system prompt.
- Send the model only the fields it needs: never password hashes, session tokens or other users' rows.
- Cap tool rounds per request. Rate limits on the endpoint are server-code's (SEC-07), and budgets on paid loops REL-14.
- Stream replies with `text/event-stream` and measure time to first token in a real browser.
- Check ids the model cites against what was retrieved.

## Gate rule

- **Gate rule SEC-53: a tool that sends, pays or deletes never acts on the model's call alone.**

The engine denies it at the edit, once per file, tells you at the commit, and denies the push.

## When the hook stops an edit

`[practices:L2:ai-features:SEC-53:<path>]` stopped an edit to a file that defines a model tool and also sends, pays or deletes. Move the action into the handler of the user's confirm request, so the tool only stores a pending action, and say so. The engine's line after the message offers `practices-allow: SEC-53 <reason>` for a false positive: for SEC-53 that means only a test file (its path or name says test) or a file that holds no tool schema or tool definition for a model. In any other file never add it: move the call, or, when the matched call only looks like one (a helper that sends nothing out), resend the same edit, since the hook stops a file once.
