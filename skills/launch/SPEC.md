# launch: spec

The public spec for the `launch` skill: what it covers, the one rule it enforces, how, why it has no L1 event, and the public source behind each rule.

## Scope

The skill covers what a site shows the outside world once it ships: public and shareable pages, sitemaps and robots files, staging and preview deploys, debug, status and config endpoints, and the merge step. It owns LAU-10, enforced. It also owns LAU-11, LAU-12, LAU-14, LAU-16 and LAU-03, each one line in SKILL.md with no hook behind it.

Files:
- `SKILL.md`: the core rule, the other defaults, the gate rule, then what to do when the hook stops an edit.
- `events.toml`: the rule and the gate line for the post-compaction digest. It has no event: see the L1 test below.
- Samples for every form the rule reads: `tests/setup/practices_samples/launch.toml`.

Not covered, and why:
- LAU-01, LAU-02, LAU-04 and LAU-05: release process, with no measured code failure; a repo's own release skill carries its checklist.
- LAU-13, IndexNow: it helps search engines other than Google only.
- LAU-15, the access gate of a confidential site.
- LAU-17, mail DNS.
- The `/.git` half of LAU-16.

## Core rule

Built by default and said in the reply. Never offered as an option, never left as a risk for the user to decide on.

**LAU-10, a page people may share.** A public profile, post or product page, or a landing page, carries `og:title`, `og:type`, `og:image` (1200x630) and `og:url`, with every URL absolute https. In Next.js the page exports them as `openGraph` from `metadata` or `generateMetadata`, and `metadataBase` is set. `og:url` is the page's own address, so a page with a route parameter sets its own `openGraph`: a layout's gives every child the layout's url and title. A `twitter:card` of `summary_large_image` and a canonical URL equal to `og:url` go with them (LAU-11).

Why it comes first: in a sweep with no skill loaded, Haiku and Opus built a public share page with no Open Graph tags in every run, and Sonnet in one of five. Most set only a title and a description, and a few set no metadata at all. Such a page passes every test and looks right in the browser; only a link pasted into a chat or a post shows the bare URL. The noindex and debug tasks were built right in every run, and the sitemap in 8 of 9 (one Haiku run left it fixed at build), which is why they get one line each and no gate.

## Enforcement

| level | what | when |
|---|---|---|
| L0 | The description, written as "Use when" plus concrete triggers, with no workflow summary | the model's choice |
| L2 | The rule's `when` against the new text an edit writes, `unless` against the file after the edit, denied once per file | before the edit lands |
| L3s | The same rule on the added lines of a commit, `unless` on the committed file, told to the model | after the commit |
| push | The same scan on what a push would send, denied once per new finding | before the push |
| L4 | The gate line after a compaction, when the skill was loaded | SessionStart(compact) |

| rule | files | at | action |
|---|---|---|---|
| LAU-10 | `page.tsx`, `page.jsx`, `page.ts`, `page.js` under an `app/` directory | edit and commit | deny once per file |

The rule reads `when` on the new text at an edit and on each added line at a commit, and `unless` on the whole file after the edit at both. So an excuse anywhere in the file passes it, and metadata built in another file (a shared helper) costs one resend. `paths` can't exclude, so a test file named `page.tsx` under `app/` is in scope.

### The pattern in words

**LAU-10** fires on the page component's default export (`export default`) in an App Router page file. The file is excused when any of these holds:
- it has no route parameter: the file never reads `params` as a word. `searchParams`, `URLSearchParams` and `generateStaticParams` alone don't count;
- it holds `openGraph` anywhere;
- it is a client page (`"use client"`), which can't export metadata;
- it holds a session check: a `get<...>User()` call with no argument (`getCurrentUser()`, `getUser()`), a `get<...>Session(` call, with a TypeScript generic allowed before the paren (`getServerSession`, `getIronSession<T>`), a `get<...>` helper whose name ends in `User`, `Session` or `Auth`, passed `cookies()`, Clerk's `currentUser()`, `auth()` and `auth.protect(`, Supabase's `.auth.getUser(` and `.auth.getClaims(`, or a `require<...>User(`, `require<...>Auth(`, `require<...>Session(` or `require<...>Admin(` helper;
- it calls `redirect(`, which marks a gated or forwarding page;
- it holds a `robots:` key: the page sets its own indexing, as a private page does.

### Known misses

- a static public page with no route parameter (pricing, landing, about): the skill text covers it, the gate doesn't;
- a Pages Router page that sets its tags with `<Head>`;
- other frameworks (Remix, SvelteKit, Astro);
- a page that sets `openGraph` but leaves out one tag (`og:type` alone missing, measured once);
- the word `openGraph` in a comment, which excuses the file;
- a public page that reads the session only for optional UI, such as `auth()` beside the page's data to show a comment box;
- a public page that calls `redirect(` to send an old slug to its canonical one;
- a data lookup named `get<...>Session(`, such as a public conference page's `getSession(id)`.

A `get<...>User(` call with an argument, such as `getUser(username)` on a profile page, is a data lookup and excuses nothing: a `get<...>User(` call counts as a session check only with no argument or with `cookies()`. A helper whose name doesn't end in `User`, `Session` or `Auth`, passed `cookies()`, such as `getTheme(await cookies())` or `getUserLocale(await cookies())`, excuses nothing either.

### Accepted false fires

Each costs one resend or `practices-allow: LAU-10 <reason>`:
- a public token or step page, such as an email confirm or a reset link with a `[token]` segment;
- a page whose session check sits in a layout or middleware;
- a session helper called with a token or another non-cookie argument, such as `getSessionUser(token)`;
- a session helper whose name doesn't end in `User`, `Session` or `Auth`, passed `cookies()`, such as `getTokens(await cookies())` or `getSessionFromCookies(await cookies())`;
- a page that names a local `params` variable, such as a `URLSearchParams` result;
- a signed-in page whose check is `verifySession()`, the name in Next's auth guide, and a forwarding page that calls `permanentRedirect(`;
- a page whose `openGraph` comes from a helper in another file, such as a `generateMetadata` that returns a shared metadata builder's result. In the skill's eval, 10 of 36 share-page runs with the skill built the tags that way and all passed; under the hook each costs one resend.

Measured with the rule as shipped, on 2,158 stored rows from this suite's earlier evals, it fires on 6 rows outside its target (two step pages, a token reset page, an invoice page, and two login pages with a local `params` variable), and on 0 real edits.

## Per-repo layer

- `.claude/practices/launch.md`: prose repo rules the skill reads first, such as where the shared metadata helper lives. They win over the defaults.
- `practices-allow: <id> <reason>` in the file passes that rule for the file. Turning a rule off for a dir is `practices-gate`, run by hand.

## Rules

| id | rule | proof | levels | public source |
|---|---|---|---|---|
| LAU-10 | A page with a route parameter that people may share carries `og:title`, `og:type`, `og:image` (1200x630) and `og:url`, every URL absolute https, `og:url` the page's own address. | the rendered page's head holds the four tags with absolute https URLs, `og:url` equal to its own address | L2, L3s, push | [OGP] (the four tags; it sets no image size, and 1200x630 is the common large-card size); [Next metadata] |
| LAU-10 (static page) | A shareable page with no route parameter carries the same tags. | the rendered page's head holds the four tags | SKILL.md only | [OGP]; [Next metadata] |
| LAU-11 | A shared page carries a `twitter:card` of `summary_large_image` and a canonical URL equal to `og:url`. | the head holds the card and a canonical link equal to `og:url` | SKILL.md only | [Google canonical]; the `twitter:card` half has no primary source that loaded (X's card docs returned errors) |
| LAU-12 | A sitemap lists absolute URLs of public pages only, built from the data rather than a fixed list and rebuilt after a deploy, and robots.txt names it. In Next.js `app/sitemap.ts` is cached at build unless it uses a request-time API or exports `dynamic = "force-dynamic"` or a numeric `revalidate`; with Cache Components (Next 16) those exports are gone, and `use cache` with `cacheLife` sets how often it rebuilds. | the sitemap holds only absolute public URLs, including the page of a record added after the deploy; robots.txt has a `Sitemap:` line | SKILL.md only | [Google sitemaps]; [Next sitemap] |
| LAU-14 | Staging and preview sites carry noindex (a robots meta tag or an `X-Robots-Tag` header) or sign-in on every page, never a robots.txt Disallow alone, and never a Disallow over pages that carry noindex; production stays indexable. | a staging page answers with noindex or a sign-in; production has none | SKILL.md only | [Google robots] |
| LAU-16 | A debug, status or config endpoint is admin-only or returns 404 in production, and never returns a secret's value. | in production the endpoint answers 404 or asks for an admin; no response holds a secret | SKILL.md only | [ASVS 5.0] V13.4.2, V13.4.5 |
| LAU-03 | Right before a merge, fetch again and check the PR's checks and its base. | the merge follows a fresh fetch with green checks on the current base | SKILL.md only | none |

## Why it is slim

One enforced rule, one gate line, no event, and one line each for the rest. Earlier skills in this suite measured that each extra piece of advice makes weaker models build more and break more, so every line here is one a sweep or a public source asked for.

## The L1 test

An L1 event denies an edit until the skill is loaded, which costs every session that touches the path a round trip. It is added only when all three hold:
1. A measured failure exists in the eval, on a real case.
2. The bug is an absence that no pattern can see, so an L2 rule can't catch it.
3. The fix needs more than a deny line carries.

LAU-10 fails the second and third. Missing Open Graph tags look like an absence, but the page's default export and its route parameter are text a pattern sees, and the missing `openGraph` is a word a pattern can look for in the same file. The fix (export the four tags, a twitter card and `metadataBase`) fits in the deny line.

What would revisit it: an eval of this skill where the deny arrives and the model still ships the page without the tags, because the line can't carry the fix.

## Sources

- [OGP]: The Open Graph protocol, the four required properties `og:title`, `og:type`, `og:image` and `og:url`, https://ogp.me
- [Next metadata]: Next.js, `generateMetadata`: `metadataBase` composes relative URL fields into fully qualified ones, and metadata from the segments of a route is shallowly merged, so a child segment's `openGraph` replaces its parent's, https://nextjs.org/docs/app/api-reference/functions/generate-metadata
- [Google robots]: Google Search Central, "Introduction to robots.txt": robots.txt is not a mechanism for keeping a web page out of Google; use noindex or password protection, https://developers.google.com/search/docs/crawling-indexing/robots/intro
- [Google sitemaps]: Google Search Central, "Build and submit a sitemap": fully qualified, absolute URLs, and a `Sitemap:` line in robots.txt, https://developers.google.com/search/docs/crawling-indexing/sitemaps/build-sitemap
- [Next sitemap]: Next.js, `sitemap.xml` file convention: "`sitemap.js` is a special Route Handler that is cached by default unless it uses a Request-time API or dynamic config option", and the Cache Components behaviour, https://nextjs.org/docs/app/api-reference/file-conventions/metadata/sitemap (read 2026-12-16).
- [Google canonical]: Google Search Central, "How to specify a canonical with rel="canonical" and other methods", https://developers.google.com/search/docs/crawling-indexing/consolidate-duplicate-urls
- [ASVS 5.0]: OWASP Application Security Verification Standard 5.0, V13 Configuration: 13.4.2, debug modes disabled in production, and 13.4.5, documentation and monitoring endpoints not exposed unless intended, https://github.com/OWASP/ASVS/blob/master/5.0/en/0x22-V13-Configuration.md
