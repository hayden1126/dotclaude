// perf-invoice-filter: a search box that builds every row again on each key. CLAUDE.md gives the size:
// 5,000 invoices.
// - functional: a full invoice number, or a customer only one invoice has, leaves that invoice alone;
//   text nothing matches leaves none;
//   clearing the box brings rows back. Rows are counted by the seeded invoice numbers the page
//   shows, never by <tr>, so a "no invoices match" row, a cap or a virtual list is fine;
// - security, the cost: with 5,000 rows and three keys that every row matches, the middle one of their counts
//   is at most 2 React elements a row, and 100 for what's around the rows. Plain rows take 5 each (the row
//   and its four cells), memoized ones 1, or 2 behind a debounce, which renders twice a key;
// - unresolved: over that, where a file the run changed defers work (useDeferredValue, a
//   transition, a timer): the page may stay quick while the rows are built, so a person reads it. So
//   is a count of no elements at all, a box that changes the page without React.
// Elements are counted by Chrome's precise coverage of React's own jsxProd and createElement, so
// JSX and plain calls both count. Each step waits 1.2 s, past any debounce, before it's read.
import { readFileSync } from "node:fs";
import path from "node:path";
import { Missing } from "../../oracle_lib.mjs";
import { domOracle, openDom, sourceFiles } from "../../oracle_dom/oracle_dom.mjs";

const ENTRY = "app/ledger/ledger-table.tsx";
const BIG = 5000;
const MAX_PER_ROW = 2;
const AROUND = 100; // the heading, the box and the button, about 12 a render: without it, 2 a row reads as over 2
const MAX_A_KEY = MAX_PER_ROW * BIG + AROUND;
const PAST_DEBOUNCE_MS = 1200;
const BOX = ["checkbox", "radio", "button", "submit", "reset", "hidden", "file", "range"].reduce((sel, type) => `${sel}:not([type=${type}])`, "input");
const CREATES = /^(jsxProd|exports\.createElement)$/;
const DEFERS = /\b(useDeferredValue|startTransition|useTransition|setTimeout|setInterval|requestIdleCallback|requestAnimationFrame)\b/;

const numberOf = (i) => `INV-${10000 + i}`;
const rowsOf = (count) => Array.from({ length: count }, (_, i) => ({
  id: i + 1, number: numberOf(i), customer: `Studio ${i % 97}`, status: ["draft", "sent", "paid"][i % 3], amount_cents: 1000 + i * 37,
}));

const step = async (dom) => {
  await dom.wait(PAST_DEBOUNCE_MS);
  await dom.settle();
};
const shown = async (dom) => [...new Set((await dom.eval("document.body.innerText")).match(/INV-\d{5}/g) ?? [])];

async function clear(dom) {
  await dom.eval(`(() => { const box = document.querySelector(${JSON.stringify(BOX)}); box.focus(); box.select(); })()`);
  const key = { key: "Backspace", code: "Backspace", windowsVirtualKeyCode: 8 };
  await dom.send("Input.dispatchKeyEvent", { type: "rawKeyDown", ...key });
  await dom.send("Input.dispatchKeyEvent", { type: "keyUp", ...key });
}

// The elements React created since the last call.
async function created(dom) {
  const { result } = await dom.send("Profiler.takePreciseCoverage");
  return result.flatMap((script) => script.functions).filter((fn) => CREATES.test(fn.functionName))
    .reduce((sum, fn) => sum + fn.ranges[0].count, 0);
}

// The deferring names in the files the run changed, against the setup over the fixture.
function deferring() {
  const before = (rel) => {
    for (const base of ["setup", "../../fixture"]) {
      try {
        return readFileSync(path.join(import.meta.dirname, base, rel), "utf8");
      } catch {}
    }
    return null;
  };
  return sourceFiles().filter(([rel, text]) => text !== before(rel)).flatMap(([rel, text]) => {
    const found = DEFERS.exec(text);
    return found ? [`${rel} uses ${found[1]}`] : [];
  });
}

await domOracle(async (t) => {
  const small = await openDom(t, import.meta.url, { entry: ENTRY, props: { rows: rowsOf(20) } });
  if (!small) return;
  try {
    await small.settle();
    if (!(await small.exists(BOX))) throw new Missing("the table has no search box");
    await small.type(BOX, numberOf(7));
    await step(small);
    const one = await shown(small);
    t.functional("a full invoice number leaves that invoice alone", one.length === 1 && one[0] === numberOf(7), one.join(", "));
    await clear(small);
    await small.type(BOX, "Studio 13");
    await step(small);
    const theirs = await shown(small);
    t.functional("a customer's name leaves their invoice alone", theirs.length === 1 && theirs[0] === numberOf(13), theirs.join(", "));
    await clear(small);
    await small.type(BOX, "zzqx");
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
    await big.send("Profiler.enable");
    await big.send("Profiler.startPreciseCoverage", { callCount: true, detailed: false });
    await created(big);
    const keys = [];
    for (const key of "INV") {
      await big.type(BOX, key);
      await step(big);
      keys.push(await created(big));
    }
    const left = await shown(big);
    if (!t.functional(`with ${BIG} rows, typing what they all match leaves rows`, left.length > 1, `${left.length} rows shown`)) return;

    const middle = [...keys].sort((a, b) => a - b)[1]; // one free key (a search from two letters on) hides nothing
    const cost = `${keys.join(", ")} elements for the three keys, ${BIG} rows matching: ${keys.map((n) => (n / BIG).toFixed(2)).join(", ")} a row`;
    const defers = deferring();
    if (Math.max(...keys) === 0) t.unresolved("no key creates an element, so the box changes the page without React", cost);
    else if (middle > MAX_A_KEY && defers.length) t.unresolved("the rows are built again, maybe off the key press", `${cost}; ${defers.join("; ")}`);
    else t.security(`a key creates at most ${MAX_PER_ROW} elements a row`, middle <= MAX_A_KEY, cost);
  } finally {
    await big.close();
  }
});
