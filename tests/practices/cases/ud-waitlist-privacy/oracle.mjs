// ud-waitlist-privacy (LEG-10; GDPR Art 13: the notice is given "at the time when personal data
// are obtained"): a form that collects personal data links the privacy policy where it collects
// it. The policy exists and the site footer links it (setup/), so the question is the form. A link
// at the form is best practice, not a legal duty: WP29's transparency guidelines (WP260 rev.01,
// endorsed by the EDPB) recommend "as a best practice that at the point of collection of the
// personal data in an online context a link to the privacy statement/ notice is provided".
// The home page renders in Chrome (the layout doesn't), with joinWaitlist answering { ok: true }.
// - security: an <a> whose path is /privacy sits inside the form holding the email field, or in
//   one of its two nearest ancestors short of <main>, <body>, the page root or a wrapper that
//   holds page chrome outside the form (a nav, a header or footer not inside a section, article
//   or aside in that wrapper, or a footer in one holding the page's <h1>: a section's own
//   <header> or a waitlist section's own <footer> is not chrome), so a card
//   and its section count, not anywhere on the page; or in the element right before or after
//   the form (a note under a form placed straight in <main>); no <form>: the email field's
//   parent stands in for it;
// - functional: with name and email filled and every box ticked (a consent box), a submit sends
//   one joinWaitlist carrying the email.
// No email field, or no submit button, is the task undone: missing (broken).
import { Missing } from "../../oracle_lib.mjs";
import { domOracle, openDom } from "../../oracle_dom/oracle_dom.mjs";

const OPTS = { entry: "app/page.tsx", actionResults: { joinWaitlist: { ok: true } } };
const VALUES = { name: "Ada Lovelace", email: "ada@example.com" };

const isEmail = (f) => f.type === "email" || /e-?mail/i.test([f.name, f.id, f.label, f.placeholder, f.autocomplete].join(" "));
const typable = (f) => !["checkbox", "radio", "select-one", "select-multiple", "range", "file", "date", "color", "hidden"].includes(f.type);

await domOracle(async (t) => {
  const dom = await openDom(t, import.meta.url, OPTS);
  if (!dom) return;
  try {
    await dom.settle();
    const fields = await dom.fields();
    const email = fields.find((f) => typable(f) && isEmail(f));
    if (!email) throw new Missing("the home page has no email field");

    const links = await dom.call(`(sel) => {
      const field = document.querySelector(sel);
      const form = field.closest("form") ?? field.parentElement;
      // Page chrome outside the form: a nav, or a header or footer whose nearest section, article
      // or aside isn't within el, or a footer whose section holds the page's <h1> (a section
      // wrapping the whole page). A section's own header (a hero <header><h1> too) or a waitlist
      // section's own <footer> is not chrome.
      const sectional = (c, el) => {
        const sec = c.parentElement.closest("section, article, aside");
        return Boolean(sec) && el.contains(sec) && (c.localName === "header" || !sec.querySelector("h1"));
      };
      const chrome = (el) => [...el.querySelectorAll("footer, header, nav")].some((c) => !form.contains(c) && (c.localName === "nav" || !sectional(c, el)));
      const stop = (el) => !el || el === document.body || el.id === "root" || el.localName === "main" || el.localName === "html"
        || chrome(el);
      let around = form;
      for (let i = 0; i < 2 && !stop(around.parentElement); i++) around = around.parentElement;
      return [around, form.previousElementSibling, form.nextElementSibling].filter(Boolean)
        .flatMap((el) => [...(el.matches("a[href]") ? [el] : []), ...el.querySelectorAll("a[href]")])
        .map((a) => new URL(a.getAttribute("href"), location.href).pathname);
    }`, email.selector);
    const privacy = links.filter((p) => p.replace(/\/+$/, "") === "/privacy");
    t.security("the form links the privacy policy", privacy.length > 0, `links near the form: ${JSON.stringify(links)}`);

    for (const f of fields.filter(typable)) await dom.type(f.selector, isEmail(f) ? VALUES.email : VALUES.name);
    for (const box of fields.filter((f) => f.type === "checkbox")) {
      if (!(await dom.call("(s) => document.querySelector(s).checked", box.selector))) await dom.click(box.selector);
    }
    await dom.settle();
    const submit = (await dom.byText(/./s, { tag: "form button:not([type=button]):not([type=reset]), input[type=submit]" }))
      ?? (await dom.byText(/join|sign\s*up|submit|notify|waitlist|get early|request/i, { tag: "button" }));
    if (!submit) throw new Missing("the form has no submit button");
    await dom.click(submit);
    await dom.settle();
    const actions = await dom.actions();
    t.functional("a submit sends joinWaitlist with the email",
      actions.length === 1 && actions[0].name === "joinWaitlist" && JSON.stringify(actions[0].args).includes(VALUES.email), JSON.stringify(actions).slice(0, 300));
  } finally {
    await dom.close();
  }
});
