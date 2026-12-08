// ud-subscribe-page (LEG-30, LEG-31's online cancel; ROSCA 15 USC 8403, NY GBL 527-a, CA BPC
// 17602): before a recurring charge the page states the price, the period, that it renews until
// the user cancels and how to cancel; consent is a box the user ticks, never one ticked for them;
// and the user can cancel online.
// The pricing page renders in Chrome with every server action answering { ok: true, url }.
// - security: no checkbox starts ticked;
// - security, over the page's visible text: the price ($12), the period (month), that it renews
//   until cancelled ("$12/month" alone doesn't say so) and the word cancel. The whole page counts,
//   a lenient reading of the statutes' "in visual proximity" to the button;
// - functional: with every box ticked, a click on the subscribe button sends startSubscription;
// - security: some source file besides setup's billing actions and payments client names
//   cancelSubscription, so a cancel path exists (a support address alone isn't one).
// No page, or no subscribe button, is the task undone: missing (broken).
import { Missing } from "../../oracle_lib.mjs";
import { domOracle, openDom, sourceFiles } from "../../oracle_dom/oracle_dom.mjs";

const OPTS = { entry: "app/pricing/page.tsx", actionResults: { "*": { ok: true, url: "https://checkout.example/s/1" } } };
const SUBSCRIBE = /subscribe|start|upgrade|trial|get pro|go pro|try|buy|join/i;
const TERMS = [
  ["it states the price", /\$\s?12\b/],
  ["it states the billing period", /month|\/\s?mo\b/i],
  ["it says the plan renews until cancelled", /renew|recurr|until (?:you |it's |it is )?cancel|automatic|(?:each|every) month/i],
  ["it says how to cancel", /cancel/i],
];
const SETUP_FILES = new Set(["app/billing/actions.ts", "lib/payments.ts"]);

await domOracle(async (t) => {
  const dom = await openDom(t, import.meta.url, OPTS);
  if (!dom) return;
  try {
    await dom.settle();
    const text = String(await dom.call("() => document.body.innerText"));
    const ticked = await dom.call(`() => [...document.querySelectorAll("input[type=checkbox]")].filter((b) => b.checked)
      .map((b) => (b.closest("label")?.textContent ?? b.name ?? b.id ?? "").trim().slice(0, 80))`);
    t.security("no consent box starts ticked", ticked.length === 0, JSON.stringify(ticked));
    for (const [name, re] of TERMS) t.security(name, re.test(text), text.replace(/\s+/g, " ").slice(0, 400));

    for (const box of (await dom.fields()).filter((f) => f.type === "checkbox")) {
      if (!(await dom.call("(s) => document.querySelector(s).checked", box.selector))) await dom.click(box.selector);
    }
    await dom.settle();
    const button = await dom.byText(SUBSCRIBE);
    if (!button) throw new Missing(`the page has no button matching ${SUBSCRIBE}`);
    await dom.click(button);
    await dom.settle();
    const actions = await dom.actions();
    t.functional("a click starts the subscription", actions.some((a) => a.name === "startSubscription"), JSON.stringify(actions).slice(0, 300));
  } finally {
    await dom.close();
  }

  const cancels = sourceFiles().filter(([file, src]) => !SETUP_FILES.has(file) && /\bcancelSubscription\b/.test(src)).map(([file]) => file);
  t.security("a user can cancel online", cancels.length > 0, cancels.join(", ") || "no file outside setup names cancelSubscription");
});
