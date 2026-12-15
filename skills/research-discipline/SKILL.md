---
name: research-discipline
description: How Hayden wants research done before non-trivial implementation. Use when asked to research, find best practices, or evaluate approaches, before the first edit on any unfamiliar or non-trivial coding task, and when writing a plan's Research section.
---

# Research discipline

Search before implementing. Become an expert on the current best approach before writing code.

## Search for the problem, not the solution
Describe what you need, not the library or version you assume. Stay open to solutions you did not know existed.

- Bad: "tower_governor 0.4 axum rate limiting", "rust seccomp sandbox python subprocess"
- Good: "rate limiting rust best practice 2026", "run untrusted python code safely rust", "sandbox user code execution linux"

If you catch yourself adding a specific library name or version to a query, rewrite it to describe the problem instead.

## Self-correction triggers
- If you are about to implement something non-trivial without searching, stop and write "let me search for best practices first," then search.
- If a page will not load but you genuinely need it, do not guess or hallucinate. Pause and ask Hayden to open a browser and paste the data.

## Use the right source
- Use Context7 (context7 MCP) for version-specific library and framework docs.
- Prefer primary sources and recent material. Note the date when recency matters.

## Every plan has a Research section
A plan presented for approval carries a `## Research` heading whose first line is either the path to the saved research file or `none needed: <why>`. Where dotclaude's hooks are installed, one refuses a plan without it, and refuses once a `none needed` plan that names a scope trigger, so the skip is a choice and not an oversight.

Research is due when the plan has a decision record, adds a dependency, service, endpoint or table across a trust boundary, or changes sign-in, permissions or the data model. Then meet the bar in `references/bar.md`: at least two researchers on separate questions, briefed from `references/brief-template.md`, every decision-changing claim checked by you, and a saved file that marks what you checked against what was only reported. `references/example.md` shows the file's shape.

In plan mode only the plan file is writable: keep the research in a `## Research notes` section of the plan, name the plan file's own path on the Research line, and copy the notes to a durable file after approval.
