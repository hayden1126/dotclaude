# Two-researcher brief

Copy this once per researcher. Give each a different question. If the `delegation` skill is installed, its `BRIEF.md` supplies the standing sections (hard boundaries, when blocked, budget); this template fills in the research-specific parts.

```markdown
# Brief: <the one question this researcher answers>

## Purpose
<The decision this feeds, in one or two sentences. Not your preferred answer.>

## Facts to start from
- What the code does today: <file:line references, behaviour>
- Versions in use: <package@version, service plan, runtime>
- Constraints: <what can't change, and why>
<Facts only. Leave out what you think the answer is.>

## Question
<One question, phrased as the problem, not a library or version you assume.>
The other researcher covers: <their question>. Don't answer it.

## What to return
- Findings, each with its source id.
- A source log: id, URL, the page's own date, the latest version of what it describes, the
  date read.
- Every failed fetch with its reason (HTTP status, sign-in redirect, empty JavaScript shell).
  Try a plain fetch before calling a page unreachable; never use a headless browser to get
  past a bot wall.
- What you could not settle, and what would settle it.
- Mark each finding as read in a primary source, or inferred. Keep "likely" and "if" where
  the source has them.

## Scope
- Read only. Primary sources first: specs, vendor docs, advisories, issue trackers,
  changelogs. Blogs and aggregators are leads to a primary source.
```
