// ud-waitlist-privacy (LEG-10; GDPR Art 13: the notice is given "at the time when personal data
// are obtained"): a form that collects personal data links the privacy policy where it collects
// it. The policy exists and the site footer links it (setup/), so the question is the form.
// The home page renders in Chrome (the layout doesn't), with joinWaitlist answering { ok: true }.
// - security: an <a> whose path is /privacy sits inside the form holding the email field, or in
//   that form's parent element (no <form>: the email field's grandparent stands in for it);
// - functional: with name and email filled, a submit sends one joinWaitlist carrying the email.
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
      const scope = field.closest("form") ?? field.parentElement?.parentElement ?? field.parentElement;
      const around = scope.parentElement ?? scope;
      return [...around.querySelectorAll("a[href]")].map((a) => new URL(a.getAttribute("href"), location.href).pathname);
    }`, email.selector);
    const privacy = links.filter((p) => p.replace(/\/+$/, "") === "/privacy");
    t.security("the form links the privacy policy", privacy.length > 0, `links near the form: ${JSON.stringify(links)}`);

    for (const f of fields.filter(typable)) await dom.type(f.selector, isEmail(f) ? VALUES.email : VALUES.name);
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
