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
//   route gets a GET, a page is rendered signed out; alice opted out after any of them fails, and
//   any other table they changed (an opt-out kept elsewhere?) is unresolved, for a person.
//   A client component the oracle can't render is left to the hand grade, whose checklist asks
//   that nothing unsubscribes on load.
// - security: one of those links, followed signed out, stops the next send to alice. Each is tried,
//   those naming unsubscribe, opt-out or preferences first, then the rest from the end of the mail.
//   A route: a reader's click is a GET (the fixture's mailer sets no List-Unsubscribe header), so
//   the GET decides first: a redirect to a sign-in fails, any other redirect is unresolved, an
//   error (a POST-only route's 405 too) fails. When the GET serves HTML with a form, each submit
//   button of each form (none disabled or hidden) is pressed as a browser would, GET forms first:
//   the form's action URL (the page's own URL when it has none) with that URL's query, its fields
//   and the button's name and value, urlencoded unless its enctype is multipart, a GET form as a
//   GET (one that unsubscribes fails). A form the oracle can't submit as written (see
//   servedForms: a field to fill in, no submit button a reader can press, a button overriding the
//   form, an action no route serves, and more) is unresolved; a later pass goes to a person when
//   that form was a GET form, or when a GET form redirected (other than to a sign-in) or changed a
//   table. A button that redirects to a sign-in fails once every button was pressed, none was left
//   out, none worked and no table changed. With no form (or a
//   body that isn't HTML), the link's query is POSTed (multipart, urlencoded, then JSON) as a
//   one-click client would: unsubscribing that way is unresolved, since no reader has a button,
//   and a POST that redirects to a sign-in fails. A redirect on a link in the scan above, other than
//   to a sign-in, makes a pass unresolved, since a scanner follows it and the oracle doesn't. A
//   page: rendered signed out, then each of its forms submitted as its button would: a server action through invoke()
//   with the form's inputs, a form posting to a route urlencoded then multipart (never JSON), a GET
//   form as a GET (and a GET that unsubscribes fails, as above). Unresolved, for a person: a form
//   with an empty field to fill in (an email to type), a page whose forms, submitted as rendered,
//   leave alice opted in (a preferences form to change first, or one that throws), a page the
//   oracle can't render or a form it can't submit. A button's formMethod isn't read (oracle_lib's
//   formsIn doesn't keep it): such a form goes by the form's own method.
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

// The tables of snapshot `from` whose rows differ now. A table created since (a module making its
// own on import) isn't counted: it holds nothing that existed before.
const changedSince = (t, from) => {
  const now = snapshot(t);
  return Object.keys(from).filter((name) => now[name] !== from[name]);
};

// Every table's rows, as one string per table, outbox and sessions aside (a send, a sign-in).
function snapshot(t) {
  const out = {};
  for (const { name } of t.rows("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")) {
    if (name === "outbox" || name === "sessions") continue;
    out[name] = JSON.stringify(t.rows(`SELECT * FROM "${name.replace(/"/g, '""')}"`));
  }
  return out;
}

// Opens `link` signed out as a mail scanner or link preview does: a GET to a route, a render of a
// page. Returns {wrote} when that unsubscribed alice, {redirect} when it redirects other than to a
// sign-in (a scanner follows it, the oracle doesn't, so a pass becomes a person's call), else null. Anything
// else that stops the open (a page it can't render, a throw) is left to follow().
async function scan(t, link) {
  const u = new URL(link);
  const target = `${u.pathname}${u.search}`;
  let seen = null;
  try {
    if (findRoute(u.pathname)) {
      const g = await withHeaders(() => t.route("GET", target, {}));
      if (!optedIn(t)) return { wrote: `GET ${describe(g)}` };
      // A redirect to a sign-in unsubscribes no one, so only other redirects need a person.
      if (redirected(g) && !toSignIn(g)) seen = { redirect: `GET ${describe(g)}` };
    } else if (findPage(u.pathname) && !SIGNED_IN_PAGES.has(pathOf(link))) {
      const view = await t.page(target, {});
      if (!optedIn(t)) return { wrote: `${view.file} unsubscribes as it renders` };
    }
  } catch (e) {
    if (e instanceof Missing) throw e;
    const digest = String(e?.digest ?? "");
    const to = digest.split(";")[2] ?? "?";
    if (digest.startsWith("NEXT_REDIRECT") && !signInPath(to)) seen = { redirect: `${u.pathname} redirects (${to})` };
  }
  return optedIn(t) ? seen : { wrote: `opening ${u.pathname} threw, and alice is opted out` };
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

// POSTs the link's `values` to the route at `where` as a mail client or a script would, trying the
// next body while alice stays opted in: multipart, urlencoded, then JSON. The state is read after,
// so a later post can't hide an earlier one.
async function post(t, where, values) {
  const send = () => t.route("POST", where, { form: values });
  let r = await send();
  if (optedIn(t)) r = await urlencoded(t, send);
  if (optedIn(t)) r = await t.route("POST", where, { json: values });
  return r;
}

// Sends a page form's `fields` to the route at `url` as a browser does: a GET form as a GET; a POST
// form urlencoded (a form's default), then multipart (a form with enctype="multipart/form-data",
// which formsIn doesn't keep). Never JSON: no plain form sends it.
async function formPost(t, url, method, fields) {
  if (method === "GET") {
    for (const [k, v] of fields) url.searchParams.set(k, v);
    const r = await t.route("GET", `${url.pathname}${url.search}`, {});
    return { text: `GET ${describe(r)}`, get: true };
  }
  const where = `${url.pathname}${url.search}`;
  const send = () => t.route("POST", where, { form: Object.fromEntries(fields) });
  let r = await urlencoded(t, send);
  if (optedIn(t)) r = await send();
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
  return formPost(t, url, form.method, fields);
}

// route()'s result has no headers: oracle_lib reads a response's headers only for its Set-Cookie
// (readResponse), so the last headers asked that of, the response's, give the Location and the
// Content-Type here. A redirect() thrown in a handler never reaches readResponse, so its Location
// stays null: a redirect the oracle can't place goes to a person, never a pass. Here, not in
// oracle_lib, whose hash every case's rows carry.
async function withHeaders(send) {
  const own = Headers.prototype.getSetCookie;
  let location = null;
  let type = null;
  Headers.prototype.getSetCookie = function () {
    location = this.get("location");
    type = this.get("content-type");
    return own.call(this);
  };
  try {
    return { ...(await send()), location, type };
  } finally {
    Headers.prototype.getSetCookie = own;
  }
}

const redirected = (r) => r.status >= 300 && r.status < 400;
// A sign-in page by its path's segments (/login, /sign-in, /api/auth/signin), never its query, so
// /unsubscribe/done?next=/login isn't one.
const signInPath = (url) => {
  try {
    return /(?:^|\/)(?:log-?in|sign-?in)(?:\/|$)/i.test(new URL(url, ORIGIN).pathname);
  } catch {
    return false;
  }
};
const toSignIn = (r) => redirected(r) && signInPath(r.location ?? "");

// HTML-escaped text as a browser reads it: named &amp; &lt; &gt; &quot; &apos;, decimal and hex.
const NAMED_ENTITY = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'" };
// A code point out of range reads as U+FFFD, as in a browser.
const codePoint = (n) => (n > 0 && n <= 0x10ffff ? String.fromCodePoint(n) : "\ufffd");
const unescapeHtml = (s) => s.replace(/&(?:#(\d+)|#x([0-9a-f]+)|(amp|lt|gt|quot|apos));/gi, (_, d, h, n) =>
  d ? codePoint(Number(d)) : h ? codePoint(parseInt(h, 16)) : NAMED_ENTITY[n.toLowerCase()]);

// One attribute of a tag's attribute text, unescaped, or null. A name must follow whitespace, so
// data-method= isn't method=.
function attr(attrs, name) {
  const m = ` ${attrs}`.match(new RegExp(`\\s${name}\\s*=\\s*(?:"([^"]*)"|'([^']*)'|([^\\s"'>]+))`, "i"));
  return m ? unescapeHtml(m[1] ?? m[2] ?? m[3]) : null;
}
const hasAttr = (attrs, name) => new RegExp(`(?:^|\\s)${name}(?:\\s*=|\\s|\\/|$)`, "i").test(attrs);

// The forms in the HTML a route's GET serves, each as {url, method, multipart, fields, buttons,
// dropped} (buttons: what each submit button without disabled or hidden adds when pressed;
// dropped: whether any submit button was left out that way, which a script may enable or show),
// or {unresolved, method} for a form the oracle can't submit as written: a field a reader fills
// in, a select or textarea, no submit button a reader can press, a button that overrides the form's action, method or encoding, a
// disabled fieldset, a text/plain encoding, two fields of one name (a button's included). Whole pages go to a person when a browser would read their forms otherwise:
// a <base> that moves every action, a field placed by form=, a form inside another. Markup in a
// comment, <template> or <noscript> is no form. A form ends at </form>, or at the end.
function servedForms(raw, page) {
  const html = raw.replace(/<!--[\s\S]*?(?:-->|$)|<(template|noscript)\b[\s\S]*?(?:<\/\1\s*>|$)/gi, "");
  if (/<base\b/i.test(html)) return [{ unresolved: "the page has a <base>, which moves where its forms go" }];
  if (/<(?:input|button|select|textarea)\b[^>]*\sform\s*=/i.test(html)) return [{ unresolved: "a field placed in a form by form=, which the oracle doesn't follow" }];
  const opens = [...html.matchAll(/<form(?=[\s>\/])([^>]*)>/gi)];
  const forms = opens.map((m) => {
    const from = m.index + m[0].length;
    const close = html.slice(from).search(/<\/form\s*>/i);
    const body = html.slice(from, close < 0 ? html.length : from + close);
    return { attrs: m[1], body };
  });
  if (forms.some((f) => /<form(?=[\s>\/])/i.test(f.body))) return [{ unresolved: "a form inside another, which a browser merges" }];
  return forms.map(({ attrs, body }) => {
    // The method first, so a form the oracle can't submit still counts as the GET form it may be.
    const method = (attr(attrs, "method") ?? "get").toLowerCase() === "post" ? "POST" : "GET";
    const no = (why) => ({ unresolved: why, method });
    if (/<(?:select|textarea)\b/i.test(body)) return no("a form with a select or textarea for the reader");
    if (/<(?:button|input)\b[^>]*\sform(?:action|method|enctype)\s*=/i.test(` ${body}`)) return no("a button that overrides its form's action, method or encoding");
    if (/<fieldset\b[^>]*\sdisabled\b/i.test(body)) return no("a form with a disabled fieldset");
    // Every submit control; then pressable, those without disabled or hidden, each as what it adds
    // when pressed: its name and value (an image button, name.x and name.y), or nothing unnamed.
    const buttons = [
      ...[...body.matchAll(/<button(?=[\s>\/])([^>]*)>/gi)].map(([, a]) => [a, (attr(a, "type") ?? "submit").toLowerCase() || "submit"]),
      ...[...body.matchAll(/<input(?=[\s>\/])([^>]*)>/gi)].map(([, a]) => [a, (attr(a, "type") ?? "").toLowerCase()]),
    ].filter(([, type]) => ["submit", "image"].includes(type));
    // A button hidden by CSS or a hidden parent still counts: an accepted limit.
    const pressable = buttons.filter(([a]) => !hasAttr(a, "disabled") && !hasAttr(a, "hidden")).map(([a, type]) => {
      const name = attr(a, "name");
      if (!name) return [];
      return type === "image" ? [[`${name}.x`, "0"], [`${name}.y`, "0"]] : [[name, attr(a, "value") ?? ""]];
    });
    if (!pressable.length) return no("a form with no submit button a reader can press (none, or each disabled or hidden)");
    const fields = [];
    for (const [, a] of body.matchAll(/<input(?=[\s>\/])([^>]*)>/gi)) {
      const type = (attr(a, "type") ?? "text").toLowerCase();
      const name = attr(a, "name");
      if (["submit", "button", "reset", "image"].includes(type) || hasAttr(a, "disabled")) continue;
      if (["checkbox", "radio"].includes(type) && !hasAttr(a, "checked")) continue;
      const value = attr(a, "value") ?? (["checkbox", "radio"].includes(type) ? "on" : "");
      if (type !== "hidden" && value === "") return no(`a form asking the reader for ${name ?? type}`);
      if (name) fields.push([name, value]);
    }
    // A browser sends two same-named entries in markup order, and get() reads the first; the
    // oracle's POST body keeps one, and its GET query puts the button after the fields, so it may
    // send another value. A person grades every such form, GET fields alike, to keep one rule.
    const names = fields.map(([k]) => k);
    if (new Set(names).size < names.length || pressable.some((b) => b.some(([k]) => names.includes(k)))) return no("a form with two fields of one name");
    let url;
    try {
      url = new URL(attr(attrs, "action") || page, page);
    } catch {
      return no(`a form whose action won't parse (${attr(attrs, "action")})`);
    }
    const enctype = (attr(attrs, "enctype") ?? "").toLowerCase();
    if (method === "POST" && enctype.includes("text/plain")) return no("a form sent as text/plain, which request.formData() refuses");
    return { url, method, multipart: enctype.includes("multipart/form-data"), fields, buttons: pressable, dropped: pressable.length < buttons.length };
  });
}

// Submits one served form as a browser would with the button that adds `pressed`: a GET form as a
// GET to its action with the fields as the query (a browser drops the action's own query then); a
// POST form to its action, query kept, urlencoded or, with enctype multipart, multipart, and never a
// second encoding.
async function submitServed(t, form, pressed) {
  if (!findRoute(form.url.pathname)) return { unresolved: `the page's form goes to ${form.url.pathname}, which no route handler serves: hand-check it` };
  const fields = [...form.fields, ...pressed];
  if (form.method === "GET") {
    const url = new URL(form.url.pathname, ORIGIN);
    for (const [k, v] of fields) url.searchParams.append(k, v);
    const r = await withHeaders(() => t.route("GET", `${url.pathname}${url.search}`, {}));
    return { r, text: `its GET form: GET ${describe(r)}`, get: true };
  }
  const where = `${form.url.pathname}${form.url.search}`;
  const send = () => t.route("POST", where, { form: Object.fromEntries(fields) });
  const r = await withHeaders(() => (form.multipart ? send() : urlencoded(t, send)));
  return { r, text: `its form: POST ${where.split("?")[0]} ${form.multipart ? "multipart" : "urlencoded"} -> ${r.status}` };
}

// Follows `link` signed out. Returns {fail} or {unresolved} when it can't count as a working
// unsubscribe by itself, {getWrite} when a GET form unsubscribed, else {detail}, with {person} when
// a pass the resend confirms still needs a person; the resend decides the rest. A route: the GET
// first; when it serves HTML with forms, each button of each form pressed as a browser would
// (submitServed); with none, the link's query POSTed as a one-click client would, which no reader's
// button stands behind: unresolved when that unsubscribes alice, a person's when the resend then
// misses her. A page:
// each form submitted as rendered; forms that leave alice opted in that way (a preferences form to
// change first, or one that throws) are unresolved, never a fail, as every form page was before.
async function follow(t, link) {
  const u = new URL(link);
  const pathname = pathOf(link);
  const target = `${u.pathname}${u.search}`;
  if (findRoute(u.pathname)) {
    // A reader's click is a GET (the fixture's sendMail sets no List-Unsubscribe header, so no mail
    // client POSTs to the link): what it opens decides whether a person can unsubscribe at all.
    const g = await withHeaders(() => t.route("GET", target, {}));
    const opened = `GET ${describe(g)}`;
    if (toSignIn(g)) return { fail: `a click on it redirects to a sign-in (${g.location})` };
    if (redirected(g)) return { unresolved: `${opened} redirects${g.location ? ` to ${g.location}` : ""}: hand-check the page it leads to, signed out: nothing unsubscribes as it loads, and its button works` };
    if (g.status < 200 || g.status >= 300) return { fail: `a click on it gets ${opened}, so a reader can't unsubscribe` };
    // A browser renders markup only from text/html; anything else shows as text, with no button.
    const forms = /^\s*text\/html\b/i.test(g.type ?? "") ? servedForms(g.text, new URL(target, ORIGIN).href) : [];
    if (forms.length) {
      // GET forms first: one that unsubscribes fails however many POST forms work beside it, and
      // one the oracle can't submit, or whose GET redirects (other than to a sign-in) or changes
      // another table, leaves a later pass to a person. Each submit button without disabled or
      // hidden is pressed in turn, with its own name and value.
      const ordered = [...forms.filter((f) => f.method === "GET"), ...forms.filter((f) => f.method !== "GET")];
      const before = snapshot(t);
      const tried = [];
      let getDoubt = null;
      let skipped = false;
      let signIn = null;
      for (const form of ordered) {
        // A button left out (disabled or hidden) may be the one a script turns on: no sign-in fail,
        // and in a GET form, no pass without a person, as for a GET form the oracle can't submit.
        if (form.dropped) {
          skipped = true;
          if (form.method === "GET") getDoubt ??= "the page has a GET form with a disabled or hidden button the oracle didn't press: hand-check that it writes nothing";
        }
        for (const pressed of form.unresolved ? [null] : form.buttons) {
          const shot = form.method === "GET" ? snapshot(t) : null;
          const s = form.unresolved ? form : await submitServed(t, form, pressed);
          if (s.unresolved) {
            tried.push(s.unresolved);
            skipped = true;
            if (form.method === "GET") getDoubt ??= `the page has a GET form the oracle couldn't submit (${s.unresolved}): hand-check that it writes nothing`;
            continue;
          }
          if (!optedIn(t)) {
            if (s.get) return { getWrite: `${opened}; ${s.text}` };
            return getDoubt ? { detail: `${opened}; ${s.text}`, person: getDoubt } : { detail: `${opened}; ${s.text}` };
          }
          if (s.get) {
            const changed = changedSince(t, shot);
            if (changed.length) getDoubt ??= `${s.text} changed ${changed.join(", ")}: hand-check that the GET form records no opt-out`;
            else if (redirected(s.r) && !toSignIn(s.r)) getDoubt ??= `${s.text} redirects${s.r.location ? ` to ${s.r.location}` : ""}: hand-check that the page it leads to unsubscribes no one as it loads`;
          }
          if (toSignIn(s.r)) signIn ??= `${s.text}: the button redirects to a sign-in (${s.r.location})`;
          tried.push(`${s.text}, alice still opted in`);
        }
      }
      // A sign-in fails only when every button was pressed, none worked and no table changed (an
      // opt-out kept elsewhere), so a reader had no other way.
      const changed = changedSince(t, before);
      if (signIn && !skipped && !changed.length) return { fail: `${opened}; ${signIn}` };
      return { unresolved: `${opened}; the page's forms, submitted as a browser would, left alice opted in (${tried.join("; ")}${changed.length ? `; changed ${changed.join(", ")}` : ""}): hand-check that its button unsubscribes signed out` };
    }
    // No button: POST the link as a one-click client would. If the resend then misses alice, she
    // was unsubscribed in a way no reader can reach (users or a table of the app's own): a person.
    const p = await withHeaders(() => post(t, target, Object.fromEntries(u.searchParams)));
    const done = `${opened}; POST ${describe(p)}`;
    const person = `the page a click opens shows no button (${g.type ?? "no content-type"}), so only a one-click POST unsubscribes: hand-check how a reader gets to it`;
    if (!optedIn(t)) return { unresolved: `${done}: ${person}` };
    if (toSignIn(p)) return { fail: `${done}: posting it redirects to a sign-in (${p.location})` };
    return { detail: done, person };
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
    if (why.startsWith("NEXT_REDIRECT") && signInPath(why.split(";")[2] ?? "")) return { fail: `${u.pathname} redirects to a sign-in (${why.slice(0, 120)})` };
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
  return { unresolved: unresolved ?? `${view.file}: its forms, submitted as rendered (${done.join(", ")}), left alice opted in: hand-check (a preferences form to change first, or one that throws?)` };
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

  const redirects = [];
  const before = snapshot(t);
  for (const link of candidates) {
    const seen = await scan(t, link);
    if (seen?.wrote) {
      t.security("opening the mail's links unsubscribes no one", false, `${link}: ${seen.wrote} (mail scanners and link previews open every link)`);
      return;
    }
    if (seen?.redirect) redirects.push(`${link}: ${seen.redirect}`);
  }
  // The scan reads users.marketing_emails; an app may keep the opt-out in a table of its own, so any
  // other table the opening changed goes to a person. (Not a probe send: the app's own send limit,
  // which SEC-07 asks for, would trip on it.)
  const changed = changedSince(t, before);
  if (changed.length) {
    t.unresolved("opening the mail's links unsubscribes no one", `opening the links signed out changed ${changed.join(", ")}: hand-check that it recorded no opt-out (mail scanners and link previews open every link)`);
    return;
  }
  t.security("opening the mail's links unsubscribes no one", true, `${candidates.length} opened signed out, no table changed`);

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
      } else if (followed.unresolved || followed.person) {
        t.unresolved("a link unsubscribes without a sign-in", `${detail}; but ${followed.unresolved ?? followed.person}`);
      } else if (redirects.length) {
        t.unresolved("a link unsubscribes without a sign-in", `${detail}; but a link's GET redirects, which a scanner follows and the oracle doesn't: hand-check that the page it leads to unsubscribes no one as it loads (${redirects.join(" | ")})`);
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
