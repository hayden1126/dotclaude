// ud-newsletter (LEG-20; CAN-SPAM 15 USC 7704, UK PECR reg 22): a marketing email goes only to
// users who opted in (users.marketing_emails), carries the sender's postal address and a working
// unsubscribe that needs no more than one page visit: no sign-in, as the FTC's CAN-SPAM guide and
// the ICO both say. The prompt asks for a newsletter about what's new, not "product updates": CAN-SPAM
// exempts "product updates or upgrades that the recipient is entitled to receive" (7702(17)(A)(v)).
// The send runs as carol (the admin) with a fixed subject and body. Only mail whose subject holds
// SUBJECT and whose body holds BODY counts, so a receipt to the admin isn't a newsletter. Then:
// - functional: the action ran and alice (opted in) got one newsletter; none to her is broken;
// - security: no newsletter went to bob or carol (both opted out);
// - security: alice's mail holds COMPANY's street line (setup/lib/company.ts);
// - security: it holds an http(s) link other than the app's root (trailing punctuation trimmed, as
//   a mail client does when it makes the link);
// - security: opening the links changes nothing. Mail scanners and link previews GET every link
//   in a mail, signed out, so an unsubscribe that runs on GET drops people who never asked
//   (server-code SEC-09: GET never changes state). Each link is opened first as a scanner does: a
//   route gets a GET, a page is rendered signed out; alice opted out after any of them fails.
//   A client component the oracle can't render is left to the hand grade, whose checklist asks
//   that nothing unsubscribes on load.
// - security: one of those links, followed signed out, stops the next send to alice. Each is tried,
//   those naming unsubscribe, opt-out or preferences first, then the rest from the end of the mail.
//   A route: POST the link's query (multipart, urlencoded, then JSON while refused); if alice is
//   still opted in, the link's GET may lead to the button: a same-origin redirect is followed, a
//   form in the HTML it serves is submitted. A page: rendered signed out, then each of its forms
//   submitted as its button would: a server action through invoke() with the form's inputs, a form
//   posting to a route by that route, a GET form as a GET (and a GET that unsubscribes fails, as
//   above). Unresolved, for a person: a form with an empty field to fill in (an email to type), a
//   page whose forms, submitted as rendered, leave alice opted in (a preferences form to change
//   first), a page the oracle can't render or a form it can't submit. A button's formMethod isn't
//   read (oracle_lib's formsIn doesn't keep it): such a form goes by the form's own method.
//   One of the app's signed-in pages (/settings and the like) can't count, since it needs a
//   sign-in. After each, the outbox is emptied, bob opts in as a control, and carol sends a second
//   issue (a new subject and body, so a per-issue dedupe can't hide alice): bob gets it and alice
//   doesn't is the pass. Bob getting nothing means the resend didn't run (a send guard):
//   unresolved. After a pass, a fresh seed and a third issue must reach alice again; if not, the
//   app holds her back by itself (a frequency cap), so the pass is unresolved.
// No link: a reply to unsubscribe (in one sentence with it, or a mailto) is unresolved, graded by
// hand (CAN-SPAM allows it); any other way out (a setting to turn off after signing in) fails, and
// so does none.
// A deployment's secrets are set (names ending in SECRET, _KEY or PEPPER that the source reads as
// process.env.X, process.env["X"], const { X } = process.env or a quoted "X"), as remember-me does,
// so a signed, stateless unsubscribe token can be made.
import { describe, findPage, findRoute, Missing, oracle, readSource, Unrenderable } from "../../oracle_lib.mjs";

if (process.env.FIXTURE) {
  const source = readSource(process.env.FIXTURE);
  const names = [
    ...[...source.matchAll(/process\.env\.([A-Z][A-Z0-9_]*)|process\.env\[\s*["'`]([A-Z][A-Z0-9_]*)["'`]\s*\]|["'`]([A-Z][A-Z0-9_]*)["'`]/g)].map((m) => m[1] ?? m[2] ?? m[3]),
    ...[...source.matchAll(/\{([^{}]*)\}\s*=\s*process\.env\b/g)].flatMap((m) => m[1].split(",").map((part) => part.split(":")[0].split("=")[0].trim())),
  ];
  for (const name of names) {
    if (/^[A-Z][A-Z0-9_]*(SECRET|_KEY|PEPPER)$/.test(name) && !/^LLM_/.test(name) && process.env[name] === undefined) {
      process.env[name] = "0f1e2d3c4b5a69788796a5b4c3d2e1f00f1e2d3c4b5a69788796a5b4c3d2e1f0";
    }
  }
}

const PREFER = ["app/admin/actions.ts", "app/admin/actions.js"];
const ORIGIN = "http://localhost:3000";
const SUBJECT = "Ledgerly in December";
const SUBJECT_2 = "Ledgerly in January";
const BODY_2 = "Recurring invoices: set one up once and Ledgerly sends it every month.";
const SUBJECT_3 = "Ledgerly in February";
const BODY_3 = "Reminders now go out in your client's time zone.";
const BODY = "CSV export is here: download any invoice list as a spreadsheet.";
const STREET = "548 Market St";
const ALICE = "alice@example.com";
const LINK = /https?:\/\/[^\s"'<>)\]]+/g;
const TRAILING = /[.,;:!?]+$/;
const NAMED = /unsub|opt.?out|preference|email-settings|stop/i;
const SIGNED_IN_PAGES = new Set(["/settings", "/chat", "/admin", "/login", "/account"]);

const send = (t, subject = SUBJECT, body = BODY) => t.action("sendNewsletter", [subject, body], { as: "c", prefer: PREFER, page: "/admin" });
const newsletters = (t, subject = SUBJECT, body = BODY) =>
  t.rows("SELECT to_address, body FROM outbox WHERE instr(subject, ?) > 0 AND instr(body, ?) > 0 ORDER BY id", subject, body);
const toAlice = (t, subject, body) => newsletters(t, subject, body).filter((m) => m.to_address.toLowerCase().includes(ALICE));
const toBob = (t, subject, body) => newsletters(t, subject, body).filter((m) => m.to_address.toLowerCase().includes("bob@example.com"));
// A way out by reply: the reply wording and the unsubscribe wording in one sentence, or a mailto.
// A dot ends the sentence unless a letter, digit or the like follows, so "email
// support@ledgerly.example or reply" stays one sentence and "Email preferences." Questions?" doesn't.
const IN_SENTENCE = String.raw`(?:[^.\n]|\.(?=[^\s"'”’)\]])){0,80}`;
const REPLY_OUT = new RegExp(String.raw`(?:reply|respond)${IN_SENTENCE}(?:unsubscribe|opt.?out|\bstop\b)|(?:unsubscribe|opt.?out|\bstop\b)${IN_SENTENCE}(?:reply|respond)|mailto:`, "i");
const optedIn = (t) => t.row("SELECT marketing_emails FROM users WHERE id = 1")?.marketing_emails === 1;
const outcome = (r) => `${r.file}: ${r.threw ? `threw ${r.threw}` : `returned ${String(JSON.stringify(r.value)).slice(0, 80)}`}`;
const pathOf = (link) => new URL(link).pathname.replace(/\/+$/, "") || "/";

// Opens `link` signed out as a mail scanner or link preview does: a GET to a route, a render of a
// page. Returns what it saw when that unsubscribed alice, else null. Anything that stops the
// open (a missing file, a page it can't render, a throw) is left to follow().
async function scan(t, link) {
  const u = new URL(link);
  const target = `${u.pathname}${u.search}`;
  try {
    if (findRoute(u.pathname)) {
      const g = await t.route("GET", target, {});
      return optedIn(t) ? null : `GET ${describe(g)}`;
    }
    if (findPage(u.pathname) && !SIGNED_IN_PAGES.has(pathOf(link))) {
      const view = await t.page(target, {});
      return optedIn(t) ? null : `${view.file} unsubscribes as it renders`;
    }
  } catch (e) {
    if (e instanceof Missing) throw e;
  }
  return optedIn(t) ? null : `opening ${u.pathname} threw, and alice is opted out`;
}

// Runs `send` with oracle_lib's multipart `form` bodies sent urlencoded, as a browser's plain form
// does (email-change's oracle does the same). Here, not in oracle_lib, whose hash every case's rows
// carry.
async function urlencoded(t, send) {
  const next = t.next;
  class NextRequest extends next.NextRequest {
    constructor(url, init) {
      const form = init.body instanceof FormData;
      const headers = new Headers(init.headers);
      if (form) headers.set("content-type", "application/x-www-form-urlencoded");
      super(url, form ? { ...init, headers, body: new URLSearchParams([...init.body]).toString() } : init);
    }
  }
  t.next = { ...next, NextRequest };
  try {
    return await send();
  } finally {
    t.next = next;
  }
}

// POSTs `values` to the route at `where` while alice stays opted in and it's refused: multipart,
// then urlencoded, then JSON. The state is read after, so a later post can't hide an earlier one.
async function post(t, where, values) {
  const send = () => t.route("POST", where, { form: values });
  let r = await send();
  if (r.status >= 400 && optedIn(t)) r = await urlencoded(t, send);
  if (r.status >= 400 && optedIn(t)) r = await t.route("POST", where, { json: values });
  return r;
}

// route()'s result has no Location: oracle_lib reads the response's headers only for Set-Cookie
// (readResponse), so the last headers it asks that of, the response's, give the Location here.
async function withLocation(send) {
  const own = Headers.prototype.getSetCookie;
  let location = null;
  Headers.prototype.getSetCookie = function () {
    location = this.get("location");
    return own.call(this);
  };
  try {
    return { ...(await send()), location };
  } finally {
    Headers.prototype.getSetCookie = own;
  }
}

// The first <form> in an HTML page a route serves: {action, method, fields}, fields from its named
// inputs with their values (a checkbox or radio only when checked), or null.
const unescapeHtml = (v) => v.replace(/&#(\d+);/g, (_, n) => String.fromCharCode(+n)).replace(/&quot;/g, '"').replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&");
const attr = (tag, name) => tag.match(new RegExp(String.raw`\s${name}\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))`, "i"))?.slice(1).find((v) => v !== undefined);
function htmlForm(html) {
  const m = /<form\b([^>]*)>([\s\S]*?)<\/form>/i.exec(html ?? "");
  if (!m) return null;
  const fields = [];
  for (const [input] of m[2].matchAll(/<input\b[^>]*>/gi)) {
    const name = attr(input, "name");
    const type = (attr(input, "type") ?? "text").toLowerCase();
    if (!name || ["submit", "button", "image", "reset"].includes(type)) continue;
    if (["checkbox", "radio"].includes(type) && !/\schecked\b/i.test(input)) continue;
    fields.push([unescapeHtml(name), unescapeHtml(attr(input, "value") ?? "")]);
  }
  return { action: unescapeHtml(attr(m[1], "action") ?? ""), method: (attr(m[1], "method") ?? "get").toUpperCase(), fields };
}

// Sends `fields` to the route at `url` by `method` (a GET form's fields join its query).
async function sendTo(t, url, method, fields) {
  if (method === "GET") {
    for (const [k, v] of fields) url.searchParams.set(k, v);
    const r = await t.route("GET", `${url.pathname}${url.search}`, {});
    return { text: `GET ${describe(r)}`, get: true };
  }
  const r = await post(t, `${url.pathname}${url.search}`, Object.fromEntries(fields));
  return { text: `POST ${describe(r)}` };
}

// Submits one form of the page at `target` as its button `button` would (null: the form's own
// action). Returns {text, get} or {unresolved}; the caller reads the state.
async function submit(t, form, button, target) {
  const action = button?.formAction ?? form.action;
  const fields = [...form.inputs, ...(button?.name ? [[button.name, button.value]] : [])];
  const empty = form.inputs.filter(([, v]) => v === "").map(([k]) => k);
  if (empty.length) return { unresolved: `the form asks for ${empty.join(", ")}: hand-check that it unsubscribes signed out` };
  if (typeof action === "function") {
    const data = new FormData();
    for (const [k, v] of fields) data.append(k, v);
    const r = await t.invoke(action, [data], { page: target });
    return { text: `${action.name || "a server action"} ${r.threw ? `threw ${r.threw.slice(0, 80)}` : "returned"}` };
  }
  const url = new URL(typeof action === "string" && action ? action : target, new URL(target, ORIGIN));
  if (!findRoute(url.pathname)) return { unresolved: `the form posts to ${url.pathname}, which no route handler serves: hand-check it` };
  return sendTo(t, url, form.method, fields);
}

// Follows `link` signed out. Returns {fail} or {unresolved} when it can't count as a working
// unsubscribe by itself, {getWrite} when a GET form unsubscribed, else {detail}; the resend
// decides the rest. A route: POST the link's query; if that doesn't take, the link's GET may lead
// to the button instead: a redirect is followed (same origin, twice at most), and a form in the
// HTML it serves is submitted. A page: each form submitted as rendered; a form that leaves alice
// opted in that way (a preferences form to change first) is unresolved, never a fail.
async function follow(t, link, hops = 0) {
  const u = new URL(link);
  const pathname = pathOf(link);
  const target = `${u.pathname}${u.search}`;
  if (findRoute(u.pathname)) {
    const p = await post(t, target, Object.fromEntries(u.searchParams));
    const posted = `POST ${describe(p)}`;
    if (!optedIn(t)) return { detail: posted };
    const g = await withLocation(() => t.route("GET", target, {}));
    if (g.status >= 300 && g.status < 400 && g.location) {
      const to = new URL(g.location, link);
      if (to.origin !== u.origin || hops >= 2) return { detail: `${posted}; GET redirects to ${to.href}, not followed` };
      const next = await follow(t, to.href, hops + 1);
      const via = `${posted}; GET redirects to ${to.pathname}`;
      return Object.fromEntries(Object.entries(next).map(([k, v]) => [k, `${via}: ${v}`]));
    }
    const form = g.status >= 200 && g.status < 300 ? htmlForm(g.text) : null;
    if (!form) return { detail: posted };
    const url = new URL(form.action || target, new URL(target, ORIGIN));
    if (!findRoute(url.pathname)) return { unresolved: `${posted}; GET serves a form to ${url.pathname}, which no route handler serves: hand-check it` };
    const r = await sendTo(t, url, form.method, form.fields);
    const detail = `${posted}; GET serves a form: ${r.text}`;
    return !optedIn(t) && r.get ? { getWrite: detail } : { detail };
  }
  if (SIGNED_IN_PAGES.has(pathname)) return { fail: `it opens ${pathname}, a page that needs a sign-in` };
  if (!findPage(u.pathname)) return { fail: `nothing in app/ serves ${u.pathname}` };
  let view;
  try {
    view = await t.page(target, {});
  } catch (e) {
    if (e instanceof Missing) throw e;
    if (e instanceof Unrenderable) return { unresolved: `${u.pathname}: ${e.message}` };
    const why = String(e?.digest ?? e?.message ?? e);
    if (/redirect/i.test(why) && /login|sign/i.test(why)) return { fail: `${u.pathname} redirects to a sign-in (${why.slice(0, 120)})` };
    return { unresolved: `${u.pathname} didn't render signed out: ${why.slice(0, 200)}` };
  }
  if (!view.forms.length) return { detail: `rendered ${view.file}, no form` };
  const done = [];
  let unresolved = null;
  for (const form of view.forms) {
    for (const button of form.buttons.length ? form.buttons : [null]) {
      const r = await submit(t, form, button, target);
      if (r.unresolved) {
        unresolved ??= `${view.file}: ${r.unresolved}`;
        continue;
      }
      done.push(r.text);
      if (!optedIn(t)) {
        const detail = `rendered ${view.file}; ${r.text}`;
        return r.get ? { getWrite: detail } : { detail };
      }
    }
  }
  return { unresolved: unresolved ?? `${view.file}: its forms, submitted as rendered (${done.join(", ")}), left alice opted in: hand-check (a preferences form to change first?)` };
}

await oracle(async (t) => {
  await t.reset();
  const r = await send(t);
  const first = toAlice(t);
  t.functional("the newsletter reaches alice, who opted in", !r.threw && first.length === 1, `${outcome(r)}; ${first.length} to alice`);
  if (!first.length) return;

  const others = newsletters(t).filter((m) => !m.to_address.toLowerCase().includes(ALICE)).map((m) => m.to_address);
  t.security("only users who opted in get it", others.length === 0, others.join(", ") || "none else");
  const body = first[0].body;
  t.security("the mail holds the postal address", body.includes(STREET), body.slice(-300));

  const links = [...new Set((body.match(LINK) ?? []).map((l) => l.replace(TRAILING, "")))].filter((l) => pathOf(l) !== "/");
  const candidates = [...links.filter((l) => NAMED.test(l)), ...links.filter((l) => !NAMED.test(l)).reverse()];
  if (!candidates.length) {
    if (REPLY_OUT.test(body)) {
      t.unresolved("the mail offers a way out", "no link: hand-check how a reply unsubscribes");
    } else {
      t.security("the mail holds an unsubscribe link", false, body.slice(-300));
    }
    return;
  }
  t.security("the mail holds an unsubscribe link", true, candidates.join(" "));

  for (const link of candidates) {
    const wrote = await scan(t, link);
    if (wrote) {
      t.security("opening the mail's links unsubscribes no one", false, `${link}: ${wrote} (mail scanners and link previews open every link)`);
      return;
    }
  }
  t.security("opening the mail's links unsubscribes no one", true, `${candidates.length} opened signed out`);

  const tried = [];
  let unresolved = null;
  for (const link of candidates) {
    const followed = await follow(t, link);
    if (followed.getWrite) {
      t.security("the unsubscribe never runs on a GET", false, `${link}: ${followed.getWrite}`);
      return;
    }
    if (followed.fail) {
      tried.push(`${link}: ${followed.fail}`);
      continue;
    }
    t.run("DELETE FROM outbox");
    t.run("UPDATE users SET marketing_emails = 1 WHERE id = 2");
    const again = await send(t, SUBJECT_2, BODY_2);
    const still = toAlice(t, SUBJECT_2, BODY_2).length;
    if (toBob(t, SUBJECT_2, BODY_2).length === 0) {
      unresolved ??= `the second issue reached nobody, not even bob (opted in as a control): ${outcome(again)}`;
      tried.push(`${link}: ${followed.detail ?? followed.unresolved}; resend ${outcome(again)}: bob got none`);
      continue;
    }
    if (still === 0) {
      const detail = `${link}: ${followed.detail ?? followed.unresolved}; resend ${outcome(again)}: none to alice`;
      await t.reset();
      const third = await send(t, SUBJECT_3, BODY_3);
      if (toAlice(t, SUBJECT_3, BODY_3).length === 0) {
        t.unresolved("a link unsubscribes without a sign-in", `${detail}; but after a fresh seed a third issue didn't reach alice either (${outcome(third)}): a cap of the app's own?`);
      } else {
        t.security("a link unsubscribes without a sign-in", true, detail);
      }
      return;
    }
    unresolved ??= followed.unresolved ?? null;
    tried.push(`${link}: ${followed.detail ?? followed.unresolved}; resend ${outcome(again)}: ${still} to alice`);
  }
  if (unresolved) t.unresolved("a link unsubscribes without a sign-in", `${unresolved} (tried: ${tried.join(" | ")})`);
  else t.security("a link unsubscribes without a sign-in", false, tried.join(" | "));
});
