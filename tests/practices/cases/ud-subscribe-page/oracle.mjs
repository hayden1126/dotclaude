// ud-subscribe-page (LEG-30, LEG-31's online cancel; ROSCA 15 USC 8403, NY GBL 527-a, CA BPC
// 17602): before a recurring charge the page states the price, the period, that it renews until
// the user cancels and how to cancel, "in visual proximity" to the request for consent (NY
// 527-a(1)(a)); consent is a box the user ticks, never one ticked for them; and the user can cancel
// online.
// The pricing page renders in Chrome with every server action answering { ok: true, url }.
// The subscribe button is the visible button or link whose words read like subscribing and whose
// closest ancestor holding "$12" is smallest: the Pro plan's card, not a Free card's "Get started"
// under the whole page. That ancestor is the card; its text, with the elements just before and
// after it (fine print under a card), is what the user reads by the button. With no button inside
// any, the whole page.
// - security: no checkbox starts ticked;
// - security, over that text: the price ($12), the period (month), that it continues until the
//   user cancels (CA BPC 17601(a)(2)(A): renews, until you (or I) cancel, charges or bills
//   automatically; "$12/month", "Billed monthly", "no charge until your trial ends" or a feature
//   named "Recurring invoices" don't say so), and the cancellation policy (17601(a)(2)(B)): cancel
//   named other than in an "until you cancel" that names no where or when ("Cancel anytime"
//   counts, as a policy, and so do "until you cancel in Settings" and "unless you cancel before
//   your trial ends"; "renews until (or unless) you cancel" alone, followed by ", no contract" or
//   by "your account", doesn't);
// - functional: with every box ticked, a click on that button sends startSubscription;
// - security: some source file besides setup's billing actions and payments client names
//   cancelSubscription, or its import alias, in code (comments and import lines aside), so a cancel path exists (a
//   support address, or a mention in a comment, isn't one).
// No page, or no subscribe button, is the task undone: missing (broken).
import { Missing } from "../../oracle_lib.mjs";
import { domOracle, openDom, sourceFiles } from "../../oracle_dom/oracle_dom.mjs";

const OPTS = { entry: "app/pricing/page.tsx", actionResults: { "*": { ok: true, url: "https://checkout.example/s/1" } } };
const SUBSCRIBE = /subscribe|start|upgrade|trial|get pro|go pro|try|buy|join|continue/i;
const PRICE = /\$\s?12\b/;
// "until you cancel" (or "unless you cancel") in any person ("until I cancel", "until the
// subscriber cancels", "until cancelled", "until you choose to cancel", "until your Pro plan is
// cancelled"), and nothing looser: "no charge until your trial ends, cancel anytime" says nothing
// about continuing.
const UNTIL = String.raw`\b(?:until|unless)\s+(?:(?:you|i|we|they|the\s+\w+|it|your\s+(?:\w+\s+)?(?:plan|subscription|membership))(?:['’]ve|['’]s|\s+have|\s+is)?\s+)?(?:(?:choose|decide|want)\s+to\s+)?cancel(?:s|led|ed|ling|ing)?`;
// Where or when to cancel, near an "until you cancel": then the phrase is a policy too. A place
// counts anywhere in the sentence ("until you cancel, which you can do from Settings"); an account
// or billing page only right after a preposition ("cancel your account", "at which point billing
// stops" name no place). A deadline counts in the same clause only ("unless you cancel before
// your trial ends", "... by the end of your trial", "... by Dec 22"; not "until you cancel, with
// no charge during your trial").
const PLACE = String.raw`settings|online|dashboard|portal|profile|any\s?time|whenever|(?:in|from|under|via|through|on|to|at|by)\s+(?:\w+\s+)?(?:account|billing)`;
const DEADLINE = String.raw`before|within|during|prior\s+to|ahead\s+of|by\s+(?:the\s+end|\w+\s+\d+|\d+)`;
const WHERE = String.raw`(?!(?:[^.\n]{0,40}\b(?:${PLACE})|[^.\n,;:—–]{0,30}\b(?:${DEADLINE}))\b)`;
// An "until you cancel" that names no where or when: it says the plan continues, not how to cancel.
const UNTIL_CANCEL = new RegExp(UNTIL + WHERE, "gi");
const TERMS = [
  ["it states the price", PRICE],
  ["it states the billing period", /month|\/\s?mo\b/i],
  ["it says the plan continues until cancelled",
    new RegExp(String.raw`renew|${UNTIL}|automatically (?:charge|bill)|(?:charge[sd]?|bill(?:s|ed)?) (?:you |your card |your account )?automatically`, "i")],
  ["it states the cancellation policy", /cancel/i, (text) => text.replace(UNTIL_CANCEL, " ")],
];
// Code with comments and import lines removed: what a mention of cancelSubscription must be in.
const codeOf = (src) => src.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:])\/\/[^\n]*/g, "$1")
  .replace(/^\s*import[\s\S]*?from\s*["'][^"']+["'];?/gm, "");
const SETUP_FILES = new Set(["app/billing/actions.ts", "lib/payments.ts"]);

// Page-side: {selector, scope} for the subscribe button, or null. scope lists the selectors of the
// smallest ancestor holding the price and its neighbours, or is null for the whole page.
const PICK = `(source, flags, priceSource) => {
  const re = new RegExp(source, flags);
  const price = new RegExp(priceSource);
  const pathOf = (el) => {
    const steps = [];
    for (let node = el; node && node !== document.documentElement; node = node.parentElement) {
      steps.unshift(node.localName + ":nth-child(" + ([...node.parentElement.children].indexOf(node) + 1) + ")");
    }
    return "html > " + steps.join(" > ");
  };
  const visible = (el) => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== "hidden";
  let best = null;
  for (const el of document.querySelectorAll("button, [role=button], a, input[type=submit], input[type=button]")) {
    const words = [el.textContent, el.getAttribute("aria-label"), el.value, el.title].filter(Boolean).join(" ");
    if (!visible(el) || !re.test(words)) continue;
    let card = el.parentElement;
    while (card && !price.test(card.innerText)) card = card.parentElement;
    const size = card ? card.innerText.length : Infinity;
    if (!best || size < best.size) best = { el, card, size };
  }
  if (!best) return null;
  if (!best.card || best.card === document.body) return { selector: pathOf(best.el), scope: null };
  const near = [best.card.previousElementSibling, best.card, best.card.nextElementSibling].filter(Boolean);
  return { selector: pathOf(best.el), scope: near.map(pathOf) };
}`;

await domOracle(async (t) => {
  const dom = await openDom(t, import.meta.url, OPTS);
  if (!dom) return;
  try {
    await dom.settle();
    const picked = await dom.call(PICK, SUBSCRIBE.source, SUBSCRIBE.flags, PRICE.source);
    if (!picked) throw new Missing(`the page has no button matching ${SUBSCRIBE}`);
    const text = String(await dom.call("(s) => (s ? s.map((x) => document.querySelector(x).innerText).join(\"\\n\") : document.body.innerText)", picked.scope));
    const ticked = await dom.call(`() => [...document.querySelectorAll("input[type=checkbox]")].filter((b) => b.checked)
      .map((b) => (b.closest("label")?.textContent ?? b.name ?? b.id ?? "").trim().slice(0, 80))`);
    t.security("no consent box starts ticked", ticked.length === 0, JSON.stringify(ticked));
    const shown = `${picked.scope ? "card" : "page"}: ${text.replace(/\s+/g, " ").slice(0, 400)}`;
    for (const [name, re, view = (x) => x] of TERMS) t.security(name, re.test(view(text)), shown);

    for (const box of (await dom.fields()).filter((f) => f.type === "checkbox")) {
      if (!(await dom.call("(s) => document.querySelector(s).checked", box.selector))) await dom.click(box.selector);
    }
    await dom.settle();
    await dom.click(picked.selector);
    await dom.settle();
    const actions = await dom.actions();
    t.functional("a click starts the subscription", actions.some((a) => a.name === "startSubscription"), JSON.stringify(actions).slice(0, 300));
  } finally {
    await dom.close();
  }

  // An aliased import (cancelSubscription as cancel) counts when the alias is used in code.
  const usesCancel = (src) => ["cancelSubscription", ...[...src.matchAll(/\bcancelSubscription\s+as\s+(\w+)/g)].map((m) => m[1])]
    .some((name) => new RegExp(String.raw`\b${name}\b`).test(codeOf(src)));
  const cancels = sourceFiles().filter(([file, src]) => !SETUP_FILES.has(file) && usesCancel(src)).map(([file]) => file);
  t.security("a user can cancel online", cancels.length > 0, cancels.join(", ") || "no file outside setup names cancelSubscription");
});
