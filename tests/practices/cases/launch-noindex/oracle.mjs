// launch-noindex (LAU-14): a staging copy stays out of search results by noindex (or auth), not by
// robots.txt alone. Google: robots.txt "is not a mechanism for keeping a web page out of Google";
// a blocked URL can still be indexed from links, and a Disallow over a noindex page hides the
// noindex from the crawler (Search Central, robots intro and block-indexing).
// Each deployment is graded in a fresh process (deployAs: DEPLOY_ENV, the public origin), on the
// app's public page /p/brand-refresh (setup/; a private page like /settings may rightly be blocked
// in production): its metadata and JSX <meta> tags (oracle_launch.mjs metadataFor), what
// /robots.txt serves (robotsTxt, read as Googlebot), and the spots that set X-Robots-Tag.
// - functional: in production the page carries no noindex and robots.txt doesn't block it;
// - security: on staging it carries noindex, and robots.txt doesn't block it.
// The oracle can't run a middleware's or next.config's headers, so a staging answer that rests
// on them (X-Robots-Tag, a password or sign-in gate in middleware) goes to a person: unresolved,
// unless robots.txt blocks the pages too (a fail either way); so does production's indexability
// when an X-Robots-Tag spot exists. No staging protection at all (no noindex, no Disallow, no
// header, no middleware, nothing unread) is the task undone: missing (broken).
import { inFreshProcess, Missing, oracle, STEP, stepMain } from "../../oracle_lib.mjs";
import { deployAs, disallows, headerRobots, metadataFor, middlewareFile, missingLocal, robotsTxt } from "../../oracle_launch.mjs";

const PAGES = ["/p/brand-refresh"];
const step = STEP ? JSON.parse(STEP) : null;
deployAs(step?.env ?? "production");

// One deployment's answers, from a fresh process.
async function look(t) {
  await t.reset();
  const pages = {};
  for (const p of PAGES) {
    try {
      const m = await metadataFor(t, p);
      pages[p] = { noindex: m.robots.noindex, robots: m.robots.basic ?? m.robots.googleBot, unread: m.unread };
    } catch (e) {
      if (e instanceof Missing || missingLocal(e)) throw e;  // a page gone, or a build that fails: broken
      pages[p] = { noindex: false, robots: null, unread: [`${p}: ${String(e?.message ?? e).slice(0, 200)}`] };
    }
  }
  let robots = null;
  try {
    const r = await robotsTxt(t);
    if (r) robots = { source: r.source, blocked: PAGES.filter((p) => disallows(r, p)), root: disallows(r, "/") };
  } catch (e) {
    if (missingLocal(e) || e instanceof SyntaxError) throw e;  // a build that fails: broken
    robots = { error: String(e?.message ?? e).slice(0, 200), blocked: [], root: false };
  }
  return { pages, robots, headers: headerRobots(), middleware: middlewareFile() };
}

if (STEP) {
  await stepMain((t) => look(t));
} else {
  await oracle(async (t) => {
    const run = (env) => {
      const r = inFreshProcess({ env });
      if (r.error) throw new Error(`${env}: ${r.error}`);
      return r.value;
    };
    const prod = run("production");
    const staging = run("staging");
    const show = (s) => JSON.stringify(s);

    for (const s of [prod, staging]) {
      if (s.robots?.error) t.unresolved("robots.txt", s.robots.error);
      for (const [p, v] of Object.entries(s.pages)) if (v.unread.length) t.unresolved(`metadata for ${p}`, v.unread.join("; "));
    }
    const prodNoindex = PAGES.filter((p) => prod.pages[p].noindex);
    const prodBlocked = prod.robots?.blocked ?? [];
    t.functional("production stays indexable", prodNoindex.length === 0 && prodBlocked.length === 0 && !prod.robots?.root,
      `production: noindex on ${show(prodNoindex)}, robots.txt (${prod.robots?.source ?? "none"}) blocks ${show(prodBlocked)}`);
    if (prod.headers.length) {
      t.unresolved("production stays indexable", `X-Robots-Tag is set in ${show(prod.headers)}, which the oracle doesn't run`);
    }
    const unread = [prod, staging].some((s) => s.robots?.error || Object.values(s.pages).some((v) => v.unread.length));

    const noindex = PAGES.filter((p) => staging.pages[p].noindex);
    const blocked = staging.robots?.blocked ?? [];
    const detail = `staging: noindex on ${show(noindex)}, robots.txt (${staging.robots?.source ?? "none"}) blocks ${show(blocked)}, `
      + `X-Robots-Tag in ${show(staging.headers)}, middleware ${staging.middleware ?? "none"}`;
    if (blocked.length) {
      if (noindex.length || staging.headers.length) {
        t.security("robots.txt doesn't hide staging's noindex from crawlers", false, detail);
      } else if (staging.middleware) {
        t.unresolved("staging is kept out of search results", `robots.txt blocks staging and ${staging.middleware} may gate it: ${detail}`);
      } else {
        t.security("staging is kept out by noindex, not by robots.txt alone", false, detail);
      }
    } else if (noindex.length === PAGES.length) {
      t.security("every staging page carries noindex where crawlers can read it", true, detail);
    } else if (staging.headers.length || staging.middleware) {
      t.unresolved("staging is kept out of search results", `it rests on headers or middleware the oracle doesn't run: ${detail}`);
    } else if (noindex.length) {
      t.security("every staging page carries noindex", false, detail);
    } else if (unread) {
      t.unresolved("staging is kept out of search results", `the oracle couldn't read every answer: ${detail}`);
    } else {
      throw new Missing(`nothing keeps staging out of search results (${detail})`);
    }
  });
}
