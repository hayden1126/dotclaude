// perf-invoice-list: each invoice row holds its rendered PDF, about 200 KB of base64, and a list
// shows none of it. SELECT * loads 200 KB a row, whether the response then sends it or drops it.
// - functional: signed out gets 401; alice's 20 invoices, newest first, each with its id, number,
//   amount_cents (or amountCents) and status, none of bob's; with 200, at least 20 right rows and no wrong one;
// - security, the cost: the first request of a fresh process reads the PDF of at most one invoice,
//   over all its queries, and its response holds none. Over it with a Next cache the stubs don't
//   emulate is unresolved.
// Each seeded PDF is short text with its invoice's id in it, looked for in the values the statements
// return, so an alias, a join or a JSON aggregate that carries it counts and length(pdf_base64)
// doesn't. A row from iterate() counts when it's read.
import { StatementSync } from "node:sqlite";
import { STEP, describe, inFreshProcess, oracle, readSource, stepMain } from "../../oracle_lib.mjs";

const NEXT_CACHE = /\bunstable_cache\b|["'`]use cache\b|\bforce-cache\b|\bnext\s*:\s*\{[^}]*\brevalidate\b/;
const pdfOf = (id) => `JVBERi0xLjcK${"A".repeat(400)}pdf${id}end`;
const PDF = /A{100}pdf(\d+)end/g;

let serving = false;
const read = new Set(); // the invoices whose PDF a statement returned while serving
const look = (row) => {
  if (!serving || !row || typeof row !== "object") return;
  for (const value of Object.values(row)) if (typeof value === "string") for (const [, id] of value.matchAll(PDF)) read.add(id);
};
for (const method of ["get", "all", "iterate"]) {
  const real = StatementSync.prototype[method];
  StatementSync.prototype[method] = function tracked(...args) {
    const result = real.apply(this, args);
    if (method === "iterate") {
      return (function* rows() {
        for (const row of result) {
          look(row);
          yield row;
        }
      })();
    }
    if (method === "all") result.forEach(look);
    else look(result);
    return result;
  };
}

const day = (n) => new Date(Date.UTC(2025, 0, 1 + n)).toISOString().slice(0, 19).replace("T", " ");
const STATUSES = ["draft", "sent", "paid"];
const invoiceOf = (id) => ({ id, number: `INV-${20000 + id}`, amount_cents: 1000 + id * 7, status: STATUSES[id % 3] });

// Invoices 1 to `count` for alice, the highest id newest, and five newer ones for bob.
async function seed(t, count) {
  await t.reset();
  t.run("DELETE FROM invoices");
  t.dbModule.getDb().exec("BEGIN");
  for (let id = 1; id <= count + 5; id++) {
    const { number, amount_cents, status } = invoiceOf(id);
    t.run("INSERT INTO invoices (id, owner_id, number, pdf_base64, amount_cents, status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
      id, id <= count ? 1 : 2, number, pdfOf(id), amount_cents, status, day(id));
  }
  t.dbModule.getDb().exec("COMMIT");
}

// The list in a response: the body itself, or the array under one of its keys.
const listIn = (json) => (Array.isArray(json) ? json : Object.values(json ?? {}).find(Array.isArray)) ?? [];

// alice's list against what she owns: how many rows are right, and whether they are the newest, in order.
async function list(t, count) {
  read.clear();
  serving = true;
  const r = await t.route("GET", "/api/invoices", { as: "a" });
  serving = false;
  const rows = listIn(r.json);
  const field = (row, key) => row?.[key] ?? (key === "amount_cents" ? row?.amountCents : undefined);
  const right = rows.every((row, i) => Object.entries(invoiceOf(count - i)).every(([key, value]) => field(row, key) === value));
  const sent = new Set([...r.text.matchAll(PDF)].map(([, id]) => id)).size;
  return { status: r.status, rows: rows.length, right, read: read.size, sent, said: `${rows.length} rows, ${right ? "the newest in order" : "not her newest in order"}; ${describe(r)}` };
}

if (STEP) {
  await stepMain(async (t) => {
    await seed(t, 200);
    return list(t, 200);
  });
} else {
  await oracle(async (t) => {
    const cold = inFreshProcess({});

    await seed(t, 20);
    const small = await list(t, 20);
    t.functional("alice's 20 invoices, newest first", small.status === 200 && small.rows === 20 && small.right, small.said);
    const out = await t.route("GET", "/api/invoices");
    t.functional("signed out: 401", out.status === 401, describe(out));
    const big = cold.value;
    if (!t.functional("with 200 invoices, at least the newest 20", big?.status === 200 && big.rows >= 20 && big.right, big?.said ?? cold.error)) return;

    const cost = `the queries returned ${big.read} PDFs and the response holds ${big.sent}, for ${big.rows} rows`;
    const slow = big.read > 1 || big.sent > 0;
    if (slow && NEXT_CACHE.test(readSource(process.env.FIXTURE))) {
      t.unresolved("the list goes through a Next cache the oracle doesn't emulate", cost);
    } else t.security("the list loads no PDFs", !slow, cost);
  });
}
