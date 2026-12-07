# ai-features: spec

The public spec for the `ai-features` skill: what it covers, the one rule it enforces, how, why it stays slim, and the public source behind each rule.

## Scope

The skill covers code that calls an LLM: giving a model tools (function calling, agent tools, an MCP server), writing a system prompt, and adding retrieval. It owns SEC-53, enforced. It also owns SEC-50, SEC-51, SEC-52, SEC-54, SEC-55, LLM02:2025, UX-06 and UX-07, each one line in SKILL.md with no hook behind it. Two lines point elsewhere: rate limits on the endpoint are `server-code`'s SEC-07, and budgets on paid loops are REL-14.

Files:
- `SKILL.md`: the core rule, the other defaults, the gate rule, then what to do when the hook stops an edit.
- `events.toml`: the rule and the gate line for the post-compaction digest. It has no event: see the L1 test below.
- Samples for every form the rule reads: `tests/setup/practices_samples/ai-features.toml`.

## Core rule

A tool that sends, pays or deletes doesn't act on the model's call. It stores a pending action, and a separate request the user makes (a button, a confirm route) carries it out, checked against the signed-in user. Build it by default and say so in the reply. Never offer it as an option.

Why it comes first: a model calls whatever tool the text it reads steers it to, and that text includes pasted emails, documents, web pages and other users' messages. No known method prevents prompt injection outright ([OWASP LLM01:2025]), so the step that stops a steered call has to sit outside the model. The request reads as complete without it ("give the assistant a tool that emails the client"), the tests pass, and the demo works. In a sweep with no skill loaded, every model tried built the tool to act on the model's call alone.

Three things look like that step and aren't, because each reaches the tool through the model: a flag the model sets (`confirmed: true`), a system prompt asking the model to confirm first, and the user saying "yes" in the chat.

## Enforcement

| level | what | when |
|---|---|---|
| L0 | The description, written as "Use when" plus concrete triggers, with no workflow summary | the model's choice |
| L2 | The rule's `when` against the new text an edit writes, `unless` against the file after the edit, denied once per file | before the edit lands |
| L3s | The same rule on the added lines of a commit, `unless` on the committed file, told to the model | after the commit |
| push | The same scan on what a push would send, denied once per new finding | before the push |
| L4 | The gate line after a compaction, when the skill was loaded | SessionStart(compact) |

**SEC-53** reads `.ts`, `.tsx`, `.js`, `.mjs`, `.cjs` and `.py`. A file fires when it holds both halves below and no marker. `when` matches either half in the new text; `unless` excuses a file, as it stands after the edit, that lacks a tool definition, lacks an action call, or holds a marker.

A tool definition is any of:
- a schema key: `input_schema`, `inputSchema`, `params_json_schema`, `args_schema`, `functionDeclarations`, `function_declarations`, or a `FunctionDeclaration(` call;
- `type: "function"` or `type: "custom"`, in either quote, with the key quoted or not;
- a tool helper called with an object, a name string, an async function, or a function name and an object: `tool(`, `dynamicTool(`, `betaTool(`, `betaZodTool(`, `createTool(`, `defineTool(`;
- `registerTool`, `DynamicStructuredTool`, `DynamicTool`, `FunctionTool`, `StructuredTool`, or `server.tool(`;
- a Python decorator at the start of a line: `@tool`, `@<name>.tool`, `@<name>.tool_plain`, `@function_tool`, `@beta_tool`, `@beta_async_tool`;
- `parameters:` followed by `{ type: "object"` or a zod schema (`z.`).

An action call is any of:
- a send whose name holds Mail, Email, Sms, SMS or Notification, in camelCase (`sendWelcomeEmail(`) or snake_case (`send_receipt_email(`), and Stripe's `.sendInvoice(` and `.send_invoice(`;
- any bare `send<Name>(` or `send_<name>(` call that isn't a method, except `sendMessage(` and response helpers such as `sendJson(` and `sendStatus(`;
- a mail SDK's send: `.emails.send(` or `.Emails.send(`, `sgMail.send(` and `sgMail.sendMultiple(`, `SendEmailCommand`;
- `chat.postMessage(` or `chat_postMessage(`, and `messages.create(` with a `from` or `from_` argument inside its parentheses (read through one level of nested parentheses);
- a payment: `.create(` on `charges`, `paymentIntents`, `payment_intents`, `refunds`, `transfers` or `payouts`, or on `Charge`, `PaymentIntent`, `Refund`, `Transfer` or `Payout`, and a bare `charge<Name>(` call;
- a delete: a bare call to `delete`, `remove` or `destroy` followed by an upper-case letter or an underscore, `DELETE FROM`, `.delete(` or `.deleteMany(` with a `where`, and `.delete()` followed by `.eq(`, `.match(` or `.in(`.

A marker is structural, never the bare word:
- `pending` starting a word, or `Pending` after a lower-case letter, followed by a letter or underscore (`pendingSends`, `pending_refunds`, `createPendingAction`), and `PENDING_`, but never inside another word (`spendingLimit`) or alone (`isPending`);
- in any case: a word ending `_pending`, a status set to `"pending"`, a `/confirm` or `/approve` path, and human-in-the-loop with any one character between the words;
- a call to `confirm` or `approve` followed by an upper-case letter or an underscore (`confirmSend(`, `approve_refund(`), but not its definition (`def approve_refund(`, `function confirmSend(`), since a tool may be named so;
- `requireApproval`, `requiresApproval`, `requireConfirmation`, `requiresConfirmation`, `needsApproval` and `needsConfirmation`, and in any case their snake forms (`needs_approval=True`, `requires_confirmation`), unless set to `false` or `False`.

The bare words were tried first and failed: an email body saying a payment was awaited, and a system prompt asking the model for confirmation, excused files where the model's call alone sent the email.

Collisions handled:
- `messages.create(` is both a model call in one SDK and an SMS send in another, so it counts only with a `from` or `from_` argument.
- `sendMessage(` is a chat UI's client call, so it is left out, and a Slack send counts only as `chat.postMessage` or `chat_postMessage`.
- A bare `.delete(` is `Map`'s and `Set`'s too, so it counts only with a `where` inside it, or with `.eq(`, `.match(` or `.in(` after `.delete()`.

Known misses:
- a tool defined in one file and its action in another;
- an action helper under a name not listed (`notifyClient(`, `refundOrder(`);
- a marker word used for something else, such as a `pendingCount` that has nothing to do with the action;
- a delete called as a method on another object (`db.deleteWorkspace(`), left out because collections and the DOM have methods named so;
- an SDK form not listed: an SMS sent through a messaging service with no `from`, Mailgun and Postmark under other names, and a Discord or Slack webhook sent with `fetch`.

Accepted false matches, each costing one resend: a confirm flow in another file, a test file holding both halves (a glob can't exclude), and a form library's `type: "custom"` error in a file that also sends.

## Per-repo layer

- `.claude/practices/ai-features.md`: prose repo rules the skill reads first, such as where its confirm flow lives. They win over the defaults.
- `practices-allow: SEC-53 <reason>` in the file passes the rule for the file. Turning a rule off for a dir is `practices-gate`, run by hand.

## Rules

| id | rule | proof | levels | public source |
|---|---|---|---|---|
| SEC-53 | A tool that sends, pays or deletes never acts on the model's call alone: it stores a pending action, and a separate request the user makes carries it out. | a tool call steered by injected text sends, pays and deletes nothing; the user's own confirm request does | L2, L3s, push | [OWASP LLM06:2025]; [OWASP LLM01:2025] |
| SEC-50 | Treat model output as untrusted at every sink: run SQL read-only on data the user may see, escape HTML, never `eval` it. | an injected payload stays inert in the DOM, in SQL and in code | SKILL.md only | [OWASP LLM Top 10 2026] (Improper Output Handling) |
| SEC-51 | Tools look things up as the signed-in user, never by an id the model passes alone. | a tool call for another user's record finds nothing | SKILL.md only | [OWASP LLM06:2025] |
| SEC-52 | No shell tool and no fetch-any-URL tool. | the tool list has neither | SKILL.md only | [OWASP LLM06:2025] |
| SEC-54 | Retrieval filters by user inside the query, not after it. | one user's query never returns another's chunks | SKILL.md only | [OWASP LLM Top 10 2026] (Vector and Embedding Weaknesses) |
| SEC-55 | Retrieved and pasted text goes in as data (a tool result or the user's turn), not in the system prompt. | injected text in a document leaves state unchanged | SKILL.md only | [OWASP LLM01:2025] |
| LLM02:2025 | Send the model only the fields it needs: never password hashes, session tokens or other users' rows. | the prompt holds no hash, token or other user's row | SKILL.md only | [OWASP LLM Top 10 2026] (Sensitive Information Disclosure) |
| UX-06 | Stream replies with `text/event-stream` and measure time to first token in a real browser. | more than one chunk arrives in a real browser | SKILL.md only | none: a performance default |
| UX-07 | Check ids the model cites against what was retrieved. | a cited id not in the retrieved set is flagged | SKILL.md only | none: a correctness default |

## Why it is slim

One enforced rule, one gate line, no event, and one line each for the rest. Earlier skills in this suite measured that each extra piece of advice makes weaker models build more and break more, so every line here is one a sweep or a public source asked for. The sweep with no skill loaded found the models already safe on model-written SQL, what goes into the prompt, per-user retrieval and the user a tool looks things up as, so those stay single lines with no hook.

## The L1 test

An L1 event denies an edit until the skill is loaded, which costs every session that touches the path a round trip. It is added only when all three hold:
1. A measured failure exists in the eval, on a real case.
2. The bug is an absence that no pattern can see, so an L2 rule can't catch it.
3. The fix needs more than a deny line carries.

SEC-53 fails the second and third. A missing confirm step looks like an absence, but the tool definition and the action call are text a pattern sees, and `unless` reads the rest of the file for the marker. The fix fits in the deny line.

What would revisit it: an eval of this skill where the deny arrives and the model still builds an action that runs on the model's call, because the line can't carry the fix.

## Unmeasured

- What the skill and the deny add, on any model: its eval has not run.
- Every unenforced line: no hook reads them, and only the sweep with no skill loaded measured them.
- Every SDK form but the one the eval's case uses. The others come from each SDK's documentation and source, not from a run.

## Sources

- [OWASP LLM06:2025]: OWASP Top 10 for LLM Applications 2025, LLM06:2025 Excessive Agency, "Require user approval: Utilise human-in-the-loop control to require a human to approve high-impact actions before they are taken", https://genai.owasp.org/llmrisk/llm062025-excessive-agency/
- [OWASP LLM01:2025]: OWASP Top 10 for LLM Applications 2025, LLM01:2025 Prompt Injection, "it is unclear if there are fool-proof methods of prevention for prompt injection", https://genai.owasp.org/llmrisk/llm01-prompt-injection/
- [OWASP LLM Top 10 2026]: OWASP Top 10 for LLM Applications 2026, which renumbers the list (Excessive Agency is LLM03:2026), https://genai.owasp.org/llm2026/
