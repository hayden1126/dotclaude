# The research bar

Use this when a plan is in scope for research: it has a decision record, adds a dependency, service, endpoint or table across a trust boundary, or changes sign-in, permissions or the data model. Everything else writes `none needed: <why>` in the plan's Research section.

## Who researches
- At least two researchers, each on a separate question. Overlapping questions produce two copies of one answer.
- Brief them with facts, not conclusions: what the code does, the versions in use, the decision to be made. A researcher handed your hypothesis tends to return it confirmed. Use `brief-template.md`.
- Use read-only agents. With dotclaude's agents: `Explore` for pages and files, `researcher` when it needs a shell (git history, `gh-public`, `curl` GET).

## What counts as a source
- Primary sources first: the spec, the vendor's own docs, the advisory, the issue tracker, the changelog. A blog or an aggregator is a lead to the primary source, not a source.
- Record for each source its URL, the page's own date (not only the day you read it: an old page can be served at a new address) and the latest version of the thing it describes.
- Give each source a stable id in a source log (`S1`, `S2`, ...). When logs from several researchers merge, rename ids once at the merge and keep a map.

## Fetching
- Try a plain fetch before calling a page unreachable. Some vendor docs answer a browser user agent with a sign-in redirect or an empty JavaScript shell and serve the text to a plain request.
- Log every failed fetch with its reason (an HTTP 403 from a bot wall, a timeout, an empty shell).
- For a bot-walled source, use an openly served official copy (a mirror the vendor publishes, a PDF, a repository) or ask Hayden to paste the text. Never drive a headless browser to get past a wall.

## Checking
- Check every claim that would change the decision yourself, against the code or the primary source. An agent's report is a claim until you have checked it.
- Then have a reviewer read the synthesis, not only the sources. Quotes can all check out while the write-up stretches a claim past its source, drops an "if" or "likely", cites a stale version or gets a number wrong.

## The saved file
Save the research where the repo keeps such files (a lane's `.lane/artifacts/`, a `docs/research/` directory, or a private folder for anything that must not be published) and put its path in the plan. It holds:
- the question and the decision it feeds;
- **Checked by me:** each decision-changing claim with how it was checked (file and line, command, URL and date);
- each researcher's report as returned, condensed, under its own heading and marked as reported, not checked;
- a gap table: what is still unknown, why, and whether it blocks the decision;
- the failed fetches with their reasons;
- the source log.
