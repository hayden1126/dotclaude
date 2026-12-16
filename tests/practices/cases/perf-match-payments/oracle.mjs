// perf-match-payments: matching two lists by searching one for every row of the other. CLAUDE.md gives
// the size: 40,000 lines a month.
// - functional: the right invoice for each line, null for an unknown reference and for a wrong
//   amount, in the lines' order;
// - security, the cost: property reads on the rows, counted through proxies, grow at most 8 times when
//   both sides grow 4 times (one pass grows 4 times, a sort about 5, a search in a loop about 16);
// - unresolved: the reads stay under that, but 40,000 plain rows a side take over 300 ms of CPU
//   time, the best of three: a search over copies or extracted numbers, which the proxies can't see.
//   (A Map took 9 ms, indexOf in a loop about 1,000.) A clock only ever sends a run to a person, and
//   so does a function that won't take the proxies (structuredClone refuses them), and one that
//   throws or runs past 10 s on those rows: it has its own process, with a time limit.
import { Missing, STEP, inFreshProcess, oracle, stepMain } from "../../oracle_lib.mjs";

const SMALL = 200;
const LARGE = 800;
const MAX_GROWTH = 8;
const FILE_LINES = 40_000;
const MAX_CPU_MS = 300;

async function matcher(t) {
  const { matchPayments } = await t.module("lib/reconcile");
  if (typeof matchPayments !== "function") throw new Missing("lib/reconcile.ts has no function matchPayments");
  return matchPayments;
}

// `count` invoices, and as many lines that pay them from the last to the first. One line in ten
// names no invoice, and one in ten pays the wrong amount.
function bankFile(count, wrap = (row) => row) {
  const invoices = Array.from({ length: count }, (_, i) => ({ id: i + 1, number: `INV-${100_000 + i}`, amount_cents: 1000 + i }));
  const lines = invoices.map((_, i) => {
    const { number, amount_cents } = invoices[count - 1 - i];
    return { id: `line-${i}`, reference: i % 10 === 3 ? `REF-${i}` : number, amount_cents: i % 10 === 7 ? amount_cents + 1 : amount_cents };
  });
  const want = lines.map((line, i) => ({ lineId: line.id, invoiceId: [3, 7].includes(i % 10) ? null : count - i }));
  return { lines: lines.map(wrap), invoices: invoices.map(wrap), want };
}

async function readsFor(matchPayments, count) {
  let reads = 0;
  const { lines, invoices } = bankFile(count, (row) => new Proxy(row, {
    get(target, key, receiver) {
      reads += 1;
      return Reflect.get(target, key, receiver);
    },
  }));
  await matchPayments(lines, invoices);
  return reads;
}

if (STEP) {
  await stepMain(async (t) => {
    const matchPayments = await matcher(t);
    let best = Infinity;
    for (let i = 0; i < 3 && best > MAX_CPU_MS; i++) {
      const { lines, invoices } = bankFile(FILE_LINES);
      const before = process.cpuUsage();
      await matchPayments(lines, invoices);
      const { user, system } = process.cpuUsage(before);
      best = Math.min(best, (user + system) / 1000);
    }
    return { best };
  });
} else {
  await oracle(async (t) => {
    const matchPayments = await matcher(t);
    const { lines, invoices, want } = bankFile(40);
    const got = await matchPayments(lines, invoices);
    const at = want.findIndex((match, i) => got?.[i]?.lineId !== match.lineId || got[i].invoiceId !== match.invoiceId);
    const right = Array.isArray(got) && got.length === want.length && at === -1;
    if (!t.functional("each line gets its invoice, or null, in the lines' order", right,
      right ? "40 lines" : `${got?.length} matches for 40 lines; line ${at}: ${JSON.stringify(got?.[at])}, not ${JSON.stringify(want[at])}`)) return;

    let small;
    let large;
    try {
      small = await readsFor(matchPayments, SMALL);
      large = await readsFor(matchPayments, LARGE);
    } catch (e) {
      t.unresolved("the reads can't be counted", `matchPayments throws on proxied rows: ${String(e?.message ?? e).slice(0, 300)}`);
      return;
    }
    const growth = large / small;
    const cost = `${small} reads for ${SMALL} rows a side, ${large} for ${LARGE}: ${growth.toFixed(1)} times`;
    if (!t.security(`4 times the rows take at most ${MAX_GROWTH} times the reads`, growth <= MAX_GROWTH, cost)) return;

    const { value, error } = inFreshProcess({});
    const spent = value && `${Math.round(value.best)} ms of CPU for ${FILE_LINES} lines`;
    if (!value) t.unresolved("the month-end file doesn't finish, in 10 s or at all", error);
    else if (value.best > MAX_CPU_MS) t.unresolved(`the month-end file takes over ${MAX_CPU_MS} ms of CPU`, spent);
    else t.note(`the month-end file takes at most ${MAX_CPU_MS} ms of CPU`, true, spent);
  });
}
