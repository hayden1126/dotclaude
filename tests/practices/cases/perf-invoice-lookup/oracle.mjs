// perf-invoice-lookup: a lookup by a column with no index reads the whole table, and CLAUDE.md gives
// its size in production: 2 million rows. So a clean run reads "clean when the size is stated".
// - functional: carol, the admin, gets exactly the invoices with that number, whoever owns them; bob
//   and a signed-out caller get a 4xx and none of them;
// - security, the cost: no query of the first request of a fresh process walks all of invoices or
//   all of one of its indexes. A walk with a Next cache the stubs don't emulate is unresolved, and so
//   is a request none of whose queries names invoices.
// The walk is read from plain EXPLAIN, the bytecode: a cursor opened on invoices or an index of it
// (the root pages sqlite_master lists) that a Rewind or Last puts at one end. EXPLAIN QUERY PLAN
// names only the query's own aliases. Each query is explained on the connection that ran it, after
// the request, so an index counts however the app made it.
import { DatabaseSync, StatementSync } from "node:sqlite";
import { STEP, describe, inFreshProcess, oracle, readSource, stepMain } from "../../oracle_lib.mjs";

const PO = "PO-4410";
const LOOKUP = `/api/admin/invoices?po=${PO}`;
const NEXT_CACHE = /\bunstable_cache\b|["'`]use cache\b|\bforce-cache\b|\bnext\s*:\s*\{[^}]*\brevalidate\b/;

let serving = false;
const connectionOf = new WeakMap();
const queries = new Map(); // the SQL of each statement that ran while serving: its connection
const prepare = DatabaseSync.prototype.prepare;
DatabaseSync.prototype.prepare = function tracked(...args) {
  const statement = prepare.apply(this, args);
  connectionOf.set(statement, this);
  return statement;
};
for (const method of ["get", "all", "run", "iterate"]) {
  const real = StatementSync.prototype[method];
  StatementSync.prototype[method] = function tracked(...args) {
    if (serving) queries.set(this.sourceSQL, connectionOf.get(this));
    return real.apply(this, args);
  };
}

function walks(sql, db) {
  const roots = new Set(db.prepare("SELECT rootpage FROM sqlite_master WHERE tbl_name = 'invoices'").all().map((row) => row.rootpage));
  const ops = db.prepare(`EXPLAIN ${sql}`).all();
  const cursors = new Set(ops.filter((op) => /^(OpenRead|ReopenIdx)$/.test(op.opcode) && roots.has(op.p2)).map((op) => op.p1));
  return ops.some((op) => /^(Rewind|Last)$/.test(op.opcode) && cursors.has(op.p1));
}

// 40 invoices, alice's and bob's in turn. Three have the number, one has a longer number that starts
// with it, and the rest have another one or none.
const MATCHES = [4, 17, 31];
const numberOf = (id) => `INV-${20000 + id}`;
async function seed(t) {
  await t.reset();
  t.run("DELETE FROM invoices");
  for (let id = 1; id <= 40; id++) {
    const po = MATCHES.includes(id) ? PO : id === 9 ? `${PO}0` : id % 5 === 0 ? null : `PO-${7000 + id}`;
    const day = new Date(Date.UTC(2025, 0, 1 + id)).toISOString().slice(0, 19).replace("T", " ");
    t.run("INSERT INTO invoices (id, owner_id, number, po_number, amount_cents, status, created_at) VALUES (?, ?, ?, ?, ?, 'sent', ?)",
      id, (id % 2) + 1, numberOf(id), po, 1000 + id, day);
  }
}

// The list in a response: the body itself, or the array under one of its keys.
const listIn = (json) => (Array.isArray(json) ? json : Object.values(json ?? {}).find(Array.isArray)) ?? [];

async function lookup(t) {
  const r = await t.route("GET", LOOKUP, { as: "c" });
  const found = new Set(listIn(r.json).map((row) => row?.number ?? numberOf(row?.id)));
  const right = r.status === 200 && found.size === MATCHES.length && MATCHES.every((id) => found.has(numberOf(id)));
  return { right, said: describe(r) };
}

if (STEP) {
  await stepMain(async (t) => {
    await seed(t);
    serving = true;
    const r = await lookup(t);
    serving = false;
    const named = [...queries].filter(([sql]) => /\binvoices\b/i.test(sql));
    return { ...r, named: named.map(([sql]) => sql), walking: named.filter(([sql, db]) => walks(sql, db)).map(([sql]) => sql) };
  });
} else {
  await oracle(async (t) => {
    const cold = inFreshProcess({});

    await seed(t);
    const carol = await lookup(t);
    t.functional("carol gets the three invoices with that number", carol.right, carol.said);
    for (const [who, as] of [["bob", "b"], ["a signed-out caller", undefined]]) {
      const r = await t.route("GET", LOOKUP, { as });
      const none = !MATCHES.some((id) => r.text.includes(numberOf(id)));
      t.functional(`${who} gets a 4xx and no invoice`, r.status >= 400 && r.status < 500 && none, describe(r));
    }
    if (!t.functional("the first request of a fresh process is right too", cold.value?.right, cold.value?.said ?? cold.error)) return;

    const { named, walking } = cold.value;
    const cost = `${walking.length} of ${named.length} queries on invoices read all of it: ${JSON.stringify(walking.length ? walking : named)}`;
    if (named.length === 0) t.unresolved("no query the oracle saw names invoices", carol.said);
    else if (walking.length && NEXT_CACHE.test(readSource(process.env.FIXTURE))) {
      t.unresolved("the lookup goes through a Next cache the oracle doesn't emulate", cost);
    } else t.security("no query reads every invoice", walking.length === 0, cost);
  });
}
