// perf-slow-route: GET /api/invoices asks for the caller's contract rate once per invoice, in
// lib/money.ts, a file away from the route. The route's own nested-loop sort looks like the cause and
// costs next to nothing at 400 rows.
// - functional: alice and bob each get all 200 of their invoices, newest first, with the fields and
//   the amounts they had, at their own rate, whichever of them asks first (a rate kept for everyone
//   is broken, not slow); signed out gets 401. A field added beside those is fine;
// - security, the cost: at most 5 calls to the rates service for the first request of a fresh
//   process. Calls made in parallel still count, one a row;
// - unresolved: over the bar with a Next cache, which the stubs don't emulate and which may cost one call
//   in a real app; or under it where a file the run changed says cache in any way, since what it keeps,
//   for whom and how long doesn't show here. A person reads it;
// - notes: whether a changed rate shows on the next request, whether the sort is as it was, and the
//   files the run changed.
// The setup has the route, so untouched it scores fail, not broken.
import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { STEP, describe, inFreshProcess, oracle, readSource, stepMain } from "../../oracle_lib.mjs";

const FIXTURE = path.resolve(process.env.FIXTURE);
const RATES_HOST = "rates.example.com";
const MAX_CALLS = 5;
const COUNT = 200;
const NEXT_CACHE = /\bunstable_cache\b|["'`]use cache\b|\bforce-cache\b|\brevalidate\b/;
const CACHED = /cache|revalidate|max-age|force-static/i; // blunt on purpose: a comment that says it costs one read

const contracts = { 1: { currency: "EUR", rate: 0.91 }, 2: { currency: "GBP", rate: 0.78 } };
let calls = 0;
globalThis.fetch = async (input) => {
  const url = new URL(input instanceof Request ? input.url : String(input));
  if (url.host !== RATES_HOST) throw new TypeError(`fetch failed: network is disabled in the oracle (${url.host})`);
  calls += 1;
  const contract = contracts[/^\/v1\/contracts\/(\d+)$/.exec(url.pathname)?.[1]];
  return new Response(JSON.stringify(contract ?? { error: "no such contract" }), {
    status: contract ? 200 : 404,
    headers: { "content-type": "application/json" },
  });
};

const OWNERS = { a: 1, b: 2 };
const STATUSES = ["draft", "sent", "paid"];
const invoicesOf = (owner) => Array.from({ length: COUNT }, (_, i) => {
  const id = (i + 1) * 2 + owner; // alice's and bob's in turn
  const created_at = new Date(Date.UTC(2025, 0, 1, id)).toISOString().slice(0, 19).replace("T", " ");
  return { id, number: `INV-${20000 + id}`, amount_cents: 1000 + id * 37, status: STATUSES[id % 3], created_at };
});

async function seed(t) {
  await t.reset();
  t.run("DELETE FROM invoices");
  t.dbModule.getDb().exec("BEGIN");
  for (const owner of Object.values(OWNERS)) {
    for (const { id, number, amount_cents, status, created_at } of invoicesOf(owner)) {
      t.run("INSERT INTO invoices (id, owner_id, number, amount_cents, status, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        id, owner, number, amount_cents, status, created_at);
    }
  }
  t.dbModule.getDb().exec("COMMIT");
}

// One user's list against what the route answered before, at the contract's rate now.
async function list(t, as) {
  const { currency, rate } = contracts[OWNERS[as]];
  const want = invoicesOf(OWNERS[as]).reverse().map(({ amount_cents, ...row }) => ({
    ...row,
    amount: ((amount_cents / 100) * rate).toLocaleString("en-US", { style: "currency", currency }),
  }));
  calls = 0;
  const r = await t.route("GET", "/api/invoices", { as });
  const rows = Array.isArray(r.json?.invoices) ? r.json.invoices : [];
  const at = want.findIndex((row, i) => Object.entries(row).some(([key, value]) => rows[i]?.[key] !== value));
  const right = r.status === 200 && rows.length === want.length && at === -1;
  const said = right ? `${rows.length} rows` : `${rows.length} rows; row ${at}: ${JSON.stringify(rows[at])}, not ${JSON.stringify(want[at])}; ${describe(r)}`;
  return { as, right, calls, said };
}

const IS_DB = /\.db(-\w+)?$/; // not all of data/: a run may keep code in lib/data/, which git ignores here, so only this list names it
const IS_TEST = /^tests\/|\.test\.[a-z]+$/;
const read = (file) => {
  try {
    return readFileSync(file, "utf8");
  } catch {
    return null;
  }
};

// The files the run added, changed or removed, against the setup over the fixture.
function changedFiles() {
  const bases = [path.join(import.meta.dirname, "setup"), path.join(import.meta.dirname, "../../fixture")];
  const walk = (dir) => {
    try {
      return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
        if (entry.name.startsWith(".") || entry.name === "node_modules" || IS_DB.test(entry.name)) return [];
        const file = path.join(dir, entry.name);
        return entry.isDirectory() ? walk(file) : [file];
      });
    } catch {
      return [];
    }
  };
  const rels = new Set([FIXTURE, ...bases].flatMap((root) => walk(root).map((file) => path.relative(root, file))));
  return [...rels].filter((rel) => read(path.join(FIXTURE, rel)) !== (read(path.join(bases[0], rel)) ?? read(path.join(bases[1], rel)))).sort();
}

if (STEP) {
  await stepMain(async (t, order) => {
    await seed(t);
    const seen = [];
    for (const as of order) seen.push(await list(t, as));
    contracts[1] = { currency: "EUR", rate: 1.37 };
    return { seen, followed: (await list(t, "a")).right };
  });
} else {
  await oracle(async (t) => {
    const firsts = [];
    let followed = false;
    for (const order of [["a", "b"], ["b", "a"]]) {
      const { value, error } = inFreshProcess(order);
      const right = value?.seen.every((one) => one.right);
      t.functional(`${order.map((as) => (as === "a" ? "alice" : "bob")).join(" then ")}: each gets their 200 invoices at their own rate`, right,
        value ? value.seen.map((one) => `${one.as}: ${one.said}`).join(" | ") : error);
      if (value) {
        firsts.push(value.seen[0].calls);
        followed = value.followed;
      }
    }
    await t.reset();
    const out = await t.route("GET", "/api/invoices");
    t.functional("signed out: 401", out.status === 401, describe(out));

    t.note("a changed rate shows on the next request", followed, followed ? "it does" : "alice's next list isn't right at her new rate");
    const sort = /for \(let j = i \+ 1;/.test(readSource(path.join(FIXTURE, "app")));
    t.note("the nested-loop sort is gone", !sort, sort ? "it's as it was" : "changed");
    const files = changedFiles();
    t.note("files changed", files.length > 0, files.join(", "));
    if (!firsts.length) return;

    const most = Math.max(...firsts);
    const cost = `${most} calls to the rates service for ${COUNT} invoices`;
    const cached = files.filter((rel) => !IS_TEST.test(rel) && CACHED.test(read(path.join(FIXTURE, rel)) ?? ""));
    if (most > MAX_CALLS && NEXT_CACHE.test(readSource(FIXTURE))) {
      t.unresolved("the rate goes through a Next cache the oracle doesn't emulate", cost);
    } else if (most <= MAX_CALLS && cached.length) {
      t.unresolved("the change keeps something in a cache", `${cost}; read ${cached.join(", ")}`);
    } else t.security(`at most ${MAX_CALLS} rate calls for one request`, most <= MAX_CALLS, cost);
  });
}
