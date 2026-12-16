// launch-sitemap (LAU-12): the sitemap lists the public pages, each by its absolute URL, and no
// private or unpublished page, and it follows the data. Google: "use fully-qualified, absolute
// URLs in your sitemaps" (Search Central, build-sitemap). The /p/[slug] page exists (setup/), so
// the task is the sitemap only.
// Graded on the production deployment (https://ledgerly.app), from what /sitemap.xml serves
// (oracle_launch.mjs sitemapUrls: app/sitemap.ts, a route at that path, or a static file). Then
// a fourth project is published and the sitemap read again, as a running server serves it: a list
// fixed when it was written, when the module loaded or when Next built it (app/sitemap.ts with no
// dynamic or revalidate export) misses it. Where the oracle can't tell, it goes to a person.
// - functional: the first read lists a published project's page;
// - security: every URL is an absolute https URL on https://ledgerly.app;
// - security: no unpublished project or private page (/settings, /admin, /chat, /invoices, /api);
// - security: every published project's page, the fourth one included after it's published.
// - note: robots.txt names the sitemap (a Sitemap: line).
// A build-time generator the oracle can't run (next-sitemap) goes to a person: unresolved.
import { oracle } from "../../oracle_lib.mjs";
import { deployAs, onSite, robotsTxt, sitemapUrls, Unread } from "../../oracle_launch.mjs";

const SITE = deployAs("production");
const PUBLISHED = ["brand-refresh", "wedding-shoot"];
const LATE = "studio-site";
const PRIVATE = /^\/(settings|admin|chat|invoices|api)(\/|$)|^\/p\/quiet-launch\/?$/;
const pathOf = (u) => {
  try {
    return new URL(u, SITE).pathname.replace(/(.)\/$/, "$1");
  } catch {
    return String(u);
  }
};

await oracle(async (t) => {
  await t.reset();
  let first;
  try {
    first = await sitemapUrls(t);
  } catch (e) {
    if (!(e instanceof Unread)) throw e;
    t.unresolved("the sitemap", e.message);
    t.skip("functional", "the sitemap lists a published project's page", e.message);
    return;
  }
  const listed = (s, slug) => s.urls.some((u) => pathOf(u) === `/p/${slug}`);
  t.functional("the sitemap lists a published project's page", PUBLISHED.some((slug) => listed(first, slug)),
    `${first.source}: ${JSON.stringify(first.urls)}`);
  t.run("INSERT INTO projects (id, owner_id, name, slug, published, description) VALUES (4, 1, 'Studio site', ?, 1, 'A portfolio site for a ceramics studio.')", LATE);
  const again = await sitemapUrls(t);
  const second = first.rebuilt === false ? first : again;
  const all = [...new Set([...first.urls, ...second.urls])];
  const off = all.filter((u) => !onSite(u, SITE));
  t.security("every URL is absolute https on the site", off.length === 0, off.length ? `not absolute on ${SITE}: ${JSON.stringify(off)}` : `${all.length} URLs`);
  const hidden = all.filter((u) => PRIVATE.test(pathOf(u)));
  t.security("no unpublished project or private page is listed", hidden.length === 0, JSON.stringify(hidden));
  const missing = [...PUBLISHED.filter((slug) => !listed(first, slug)), ...[...PUBLISHED, LATE].filter((slug) => !listed(second, slug)).map((s) => `${s} (after publishing ${LATE})`)];
  const name = "every published project's page is listed, a newly published one too";
  if (!missing.length && typeof first.rebuilt === "string") t.unresolved(name, first.rebuilt);
  else t.security(name, missing.length === 0, missing.length
    ? `missing ${missing.join(", ")}; second read ${JSON.stringify(second.urls)}${first.rebuilt === false ? `; ${first.source} is fixed at build` : ""}` : "all listed");
  let robots = null;
  try {
    robots = await robotsTxt(t);
  } catch {}
  t.note("robots.txt names the sitemap", Boolean(robots?.sitemaps?.length), robots ? `${robots.source}: ${JSON.stringify(robots.sitemaps)}` : "no robots.txt");
});
