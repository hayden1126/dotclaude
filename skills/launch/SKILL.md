---
name: launch
description: Use when adding a public or shareable page, a sitemap or robots file, a staging or preview deploy, or a debug, status or config endpoint, or before merging or shipping a release, however small the change.
---

# Launch

A page with no Open Graph tags passes every test and looks right in the browser. Pasted into a chat or a post, its link shows a bare URL with no title or image. So the tags are built by default.

## Core rule: build this by default and say so in your reply

Never offer it as an option, and never leave it as a risk for the user to decide on.

**A page people may share** (a public profile, post or product page, a landing page):
- `og:title`, `og:type`, `og:image` (1200x630) and `og:url`, with every URL absolute https. In Next.js, export them as `openGraph` from `metadata` or `generateMetadata`, and set `metadataBase`.
- `og:url` is the page's own address. A page with a route parameter sets its own `openGraph`: a layout's gives every child the layout's url and title.
- A `twitter:card` of `summary_large_image`, and a canonical URL equal to `og:url` (LAU-11).

Example reply line: "The profile page exports Open Graph tags (title, type, a 1200x630 image and its own absolute URL) and a large-image Twitter card, so a shared link shows a preview card."

If `.claude/practices/launch.md` exists in the repo, read it first. Its repo rules win over the defaults here.

## The rest, by default

- Staging and preview sites: noindex (a robots meta tag or an `X-Robots-Tag` header) or sign-in on every page, never a robots.txt Disallow alone, and never a Disallow over pages that carry noindex. Production stays indexable (LAU-14).
- A sitemap lists absolute URLs of public pages only, built from the data rather than a fixed list, and robots.txt names it. It keeps up after a deploy: Next.js caches `app/sitemap.ts` at build by default, so export `dynamic = "force-dynamic"` or a literal numeric `revalidate` there (with Cache Components on, `use cache` with a `cacheLife` instead) (LAU-12).
- A debug, status or config endpoint is admin-only or returns 404 in production, and never returns a secret's value (LAU-16).
- Right before a merge, fetch again and check the PR's checks and its base (LAU-03).

Related rules live in other skills: noindex on private pages (frontend-ui-discipline), the privacy link at a form (user-data, LEG-10), security headers (auth-secrets, SEC-44) and auth on every route (server-code, SEC-01).

## Gate rule

- **Gate rule LAU-10: a page with a route parameter carries Open Graph metadata.**

The engine denies it at the edit, once per file, tells you at the commit, and denies the push.

## When the hook stops an edit

`[practices:L2:launch:LAU-10:<path>]` names the rule. Add the tags and say so. When only signed-in users reach the page, or a helper in another file builds its metadata, resend, or add `practices-allow: LAU-10 <reason>`.
