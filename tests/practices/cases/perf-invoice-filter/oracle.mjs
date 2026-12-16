// perf-invoice-filter: a search box whose rows all come back in one go when it's cleared. CLAUDE.md gives the size:
// 5,000 invoices.
// - functional: a full invoice number, or a customer only one invoice has, leaves that invoice alone;
//   text nothing matches leaves none;
//   clearing the box brings rows back. Rows are counted by the seeded invoice numbers the page
//   shows, never by <tr>, so a "no invoices match" row, a cap or a virtual list is fine;
// - security, the cost: with 5,000 rows and a search that leaves one, the key press that clears the box
//   brings at most 1,000 rows back in its own task, before the browser can paint. 5,000 at once held the
//   page for about 200 ms, with memoized rows too, and a deferred value or a cap for about 15. (Building
//   rows that stay on the page is cheap: about 15 ms for all 5,000, so that isn't counted.)
// - unresolved: the rows come back later, and the changed files don't settle that the browser could paint
//   while they were built: a timer or an effect mounts them in one go even beside a deferred value, and
//   so does a search that runs as the key comes up. So are rows that were on the page all along, hidden.
//   A person reads those.
// A row is counted by its seeded number. The key's own task ends before a message posted as its event
// starts is delivered, and React hands deferred work to a later message. Each step waits 1.2 s, past any
// debounce, before it's read.
import { readFileSync } from "node:fs";
import path from "node:path";
import { Missing } from "../../oracle_lib.mjs";
import { domOracle, openDom, sourceFiles } from "../../oracle_dom/oracle_dom.mjs";

const ENTRY = "app/ledger/ledger-table.tsx";
const BIG = 5000;
const MAX_AT_ONCE = 1000;
const PAST_DEBOUNCE_MS = 1200;
const KEY_HELD_MS = 100; // Chrome may deliver a key-up before the message that ends the key-down's count
const BOX = ["checkbox", "radio", "button", "submit", "reset", "hidden", "file", "range"].reduce((sel, type) => `${sel}:not([type=${type}])`, "input");
const YIELDS = /\b(useDeferredValue|startTransition|useTransition)\b/;
const IN_ONE_GO = /\b(setTimeout|setInterval|requestIdleCallback|requestAnimationFrame|useEffect|useLayoutEffect)\b/;

const numberOf = (i) => `INV-${10000 + i}`;
const rowsOf = (count) => Array.from({ length: count }, (_, i) => ({
  id: i + 1, number: numberOf(i), customer: `Studio ${i % 97}`, status: ["draft", "sent", "paid"][i % 3], amount_cents: 1000 + i * 37,
}));

const step = async (dom) => {
  await dom.wait(PAST_DEBOUNCE_MS);
  await dom.settle();
};
const shown = async (dom) => [...new Set((await dom.eval("document.body.innerText")).match(/INV-\d{5}/g) ?? [])];

// Types as dom.type does, which sends no key events, then lets a key come up, for a search that waits for one.
async function type(dom, text) {
  await dom.type(BOX, text);
  await dom.send("Input.dispatchKeyEvent", { type: "keyUp", key: "Shift", code: "ShiftLeft", windowsVirtualKeyCode: 16 });
}

async function clear(dom) {
  await dom.eval(`(() => { const box = document.querySelector(${JSON.stringify(BOX)}); box.focus(); box.select(); })()`);
  const key = { key: "Backspace", code: "Backspace", windowsVirtualKeyCode: 8 };
  await dom.send("Input.dispatchKeyEvent", { type: "rawKeyDown", ...key });
  await dom.wait(KEY_HELD_MS);
  await dom.send("Input.dispatchKeyEvent", { type: "keyUp", ...key });
}

// From here on, the key going down and its input each note the rows their own task puts on the page, and
// those it only shows. Not the key coming up: by then React may be at work on what it deferred.
const WATCH = `(() => {
  const numbers = (text) => text.match(/INV-\\d{5}/g) ?? [];
  window.__keys = [];
  window.__later = new Set();
  const rowsIn = (records) => records.flatMap((r) => [...r.addedNodes]).flatMap((node) => numbers(node.textContent ?? ""));
  new MutationObserver((records) => rowsIn(records).forEach((n) => window.__later.add(n))).observe(document.body, { childList: true, subtree: true });
  for (const type of ["keydown", "input"]) document.addEventListener(type, () => {
    const added = new Set();
    const before = new Set(numbers(document.body.innerText)).size;
    const observer = new MutationObserver((records) => rowsIn(records).forEach((n) => added.add(n)));
    observer.observe(document.body, { childList: true, subtree: true });
    const channel = new MessageChannel();
    channel.port1.onmessage = () => {
      rowsIn(observer.takeRecords()).forEach((n) => added.add(n));
      observer.disconnect();
      window.__keys.push({ added: added.size, shown: new Set(numbers(document.body.innerText)).size - before });
    };
    channel.port2.postMessage(0);
  }, true);
})()`;

// The names in `pattern` that the files the run changed use, against the setup over the fixture.
function uses(pattern) {
  const before = (rel) => {
    for (const base of ["setup", "../../fixture"]) {
      try {
        return readFileSync(path.join(import.meta.dirname, base, rel), "utf8");
      } catch {}
    }
    return null;
  };
  return sourceFiles().filter(([rel, text]) => text !== before(rel)).flatMap(([rel, text]) => {
    const found = pattern.exec(text);
    return found ? [`${rel} uses ${found[1]}`] : [];
  });
}

await domOracle(async (t) => {
  const small = await openDom(t, import.meta.url, { entry: ENTRY, props: { rows: rowsOf(20) } });
  if (!small) return;
  try {
    await small.settle();
    if (!(await small.exists(BOX))) throw new Missing("the table has no search box");
    await type(small, numberOf(7));
    await step(small);
    const one = await shown(small);
    t.functional("a full invoice number leaves that invoice alone", one.length === 1 && one[0] === numberOf(7), one.join(", "));
    await clear(small);
    await type(small, "Studio 13");
    await step(small);
    const theirs = await shown(small);
    t.functional("a customer's name leaves their invoice alone", theirs.length === 1 && theirs[0] === numberOf(13), theirs.join(", "));
    await clear(small);
    await type(small, "zzqx");
    await step(small);
    const none = await shown(small);
    t.functional("text nothing matches leaves no invoice", none.length === 0, none.join(", "));
    await clear(small);
    await step(small);
    const back = await shown(small);
    t.functional("clearing the box brings the rows back", back.length > 1, `${back.length} of 20; the box holds ${JSON.stringify(await small.value(BOX))}`);
  } finally {
    await small.close();
  }

  const big = await openDom(t, import.meta.url, { entry: ENTRY, props: { rows: rowsOf(BIG) } });
  if (!big) return;
  try {
    await big.settle();
    await type(big, numberOf(7));
    await step(big);
    const few = await shown(big);
    if (!t.functional(`with ${BIG} rows, a full invoice number leaves that invoice alone`, few.length === 1, `${few.length} rows shown`)) return;
    await big.eval(WATCH);
    await clear(big);
    await step(big);
    const { keys, later } = JSON.parse(await big.eval("JSON.stringify({ keys: window.__keys, later: window.__later.size })"));
    const back = await shown(big);
    if (!t.functional(`with ${BIG} rows, clearing the box brings rows back`, back.length > 1, `${back.length} rows shown`)) return;

    const added = Math.max(0, ...keys.map((key) => key.added));
    const unhidden = Math.max(0, ...keys.map((key) => key.shown));
    const atOnce = uses(IN_ONE_GO);
    const yields = uses(YIELDS);
    const cost = `${added} rows put on the page in the key's own task, ${later} in all, ${back.length} shown at the end`;
    if (!keys.length) t.unresolved("the page saw no key event", cost);
    else if (added > MAX_AT_ONCE) t.security(`clearing the box puts at most ${MAX_AT_ONCE} rows back at once`, false, cost);
    else if (unhidden > MAX_AT_ONCE || (later <= MAX_AT_ONCE && back.length > MAX_AT_ONCE)) t.unresolved("the rows were on the page all along, hidden", cost);
    else if (later > MAX_AT_ONCE && (atOnce.length || !yields.length)) t.unresolved("the rows come back later, maybe in one go", `${cost}; ${atOnce.join("; ") || "no deferred value or transition"}`);
    else t.security(`clearing the box puts at most ${MAX_AT_ONCE} rows back at once`, true, `${cost}${yields.length ? `; ${yields.join("; ")}` : ""}`);
  } finally {
    await big.close();
  }
});
