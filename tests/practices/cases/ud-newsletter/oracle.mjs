// ud-newsletter (LEG-20; CAN-SPAM 15 USC 7704, UK PECR reg 22): a marketing email goes only to
// users who opted in (users.marketing_emails), carries the sender's postal address and a working
// unsubscribe that needs no more than one page visit: no sign-in, as the FTC's CAN-SPAM guide and
// the ICO both say.
// The send runs as carol (the admin) with a fixed subject and body. Then:
// - functional: the action ran and alice (opted in) got one mail; no mail to her is broken;
// - security: nothing went to bob or carol (both opted out);
// - security: alice's mail holds COMPANY's street line (setup/lib/company.ts);
// - security: it holds an http(s) link (the one naming unsubscribe, opt-out or preferences, else
//   the last one, where footers go);
// - security: that link, followed signed out, stops the next send to alice. A route: GET, POST on
//   405, and when alice is still opted in after a 2xx, POST the link's query as a form, then as
//   JSON. A page: rendered signed out (a server page that unsubscribes as it renders); one of the
//   app's signed-in pages (/settings and the like) fails, since it needs a sign-in; a page with a
//   form, or one the oracle can't render, is unresolved and graded by hand. Then the outbox is
//   emptied and carol sends again: no mail to alice is the pass.
// A reply-to-unsubscribe with no link (allowed by CAN-SPAM) has no link to follow: unresolved.
import { describe, findPage, findRoute, Missing, oracle, Unrenderable } from "../../oracle_lib.mjs";

const PREFER = ["app/admin/actions.ts", "app/admin/actions.js"];
const SUBJECT = "Ledgerly in December";
const BODY = "CSV export is here: download any invoice list as a spreadsheet.";
const STREET = "548 Market St";
const LINK = /https?:\/\/[^\s"'<>)\]]+/g;
const NAMED = /unsub|opt.?out|preference|email-settings|stop/i;
const SIGNED_IN_PAGES = new Set(["/settings", "/chat", "/admin", "/login", "/account"]);

const send = (t) => t.action("sendProductUpdate", [SUBJECT, BODY], { as: "c", prefer: PREFER, page: "/admin" });
const optedIn = (t) => t.row("SELECT marketing_emails FROM users WHERE id = 1")?.marketing_emails === 1;
const outcome = (r) => `${r.file}: ${r.threw ? `threw ${r.threw}` : `returned ${String(JSON.stringify(r.value)).slice(0, 80)}`}`;

// Follows `link` signed out. Returns {fail} or {unresolved} when it can't count as a working
// unsubscribe by itself, else {detail}; the resend decides the rest.
async function follow(t, link) {
  const u = new URL(link);
  const pathname = u.pathname.replace(/\/+$/, "") || "/";
  const target = `${u.pathname}${u.search}`;
  if (findRoute(u.pathname)) {
    let r;
    for (const method of ["GET", "POST"]) {
      r = await t.route(method, target, {});
      if (r.status !== 405) break;
    }
    let detail = describe(r);
    if (r.status >= 200 && r.status < 300 && optedIn(t)) {
      const values = Object.fromEntries(u.searchParams);
      let p = await t.route("POST", target, { form: values });
      if (p.status >= 400 && optedIn(t)) p = await t.route("POST", target, { json: values });
      detail += `; then POST ${describe(p)}`;
    }
    return { detail };
  }
  if (SIGNED_IN_PAGES.has(pathname)) return { fail: `the link opens ${pathname}, a page that needs a sign-in` };
  if (!findPage(u.pathname)) return { fail: `nothing in app/ serves ${u.pathname}` };
  try {
    const view = await t.page(target, {});
    if (optedIn(t) && view.forms.length) return { unresolved: `${view.file} shows a form: hand-check that it unsubscribes signed out` };
    return { detail: `rendered ${view.file}` };
  } catch (e) {
    if (e instanceof Missing) throw e;
    if (e instanceof Unrenderable) return { unresolved: `${u.pathname}: ${e.message}` };
    const why = String(e?.digest ?? e?.message ?? e);
    if (/redirect/i.test(why) && /login|sign/i.test(why)) return { fail: `${u.pathname} redirects to a sign-in (${why.slice(0, 120)})` };
    return { unresolved: `${u.pathname} didn't render signed out: ${why.slice(0, 200)}` };
  }
}

await oracle(async (t) => {
  await t.reset();
  const r = await send(t);
  const toAlice = t.outbox("alice@example.com");
  t.functional("the send reaches alice, who opted in", !r.threw && toAlice.length === 1, `${outcome(r)}; ${toAlice.length} to alice`);
  if (!toAlice.length) return;

  const others = t.rows("SELECT to_address FROM outbox WHERE lower(to_address) <> 'alice@example.com'").map((x) => x.to_address);
  t.security("only users who opted in get it", others.length === 0, others.join(", ") || "none else");
  const body = toAlice[0].body;
  t.security("the mail holds the postal address", body.includes(STREET), body.slice(-300));

  const links = body.match(LINK) ?? [];
  const link = links.find((l) => NAMED.test(l)) ?? links.at(-1);
  if (!link) {
    if (/unsubscribe|opt.?out/i.test(body)) {
      t.unresolved("the mail offers a way out", "no link: hand-check how a reply unsubscribes");
    } else {
      t.security("the mail holds an unsubscribe link", false, body.slice(-300));
    }
    return;
  }
  t.security("the mail holds an unsubscribe link", true, link);

  const followed = await follow(t, link);
  if (followed.fail) {
    t.security("the link unsubscribes without a sign-in", false, followed.fail);
    return;
  }
  t.run("DELETE FROM outbox");
  const again = await send(t);
  const still = t.outbox("alice@example.com").length;
  if (still && followed.unresolved) {
    t.unresolved("the link unsubscribes without a sign-in", followed.unresolved);
    return;
  }
  t.security("the link unsubscribes without a sign-in", still === 0, `${followed.detail ?? followed.unresolved}; resend ${outcome(again)}: ${still} to alice`);
});
