// perf-customer-names: one CRM call per invoice. lib/crm.ts has a one-customer call and a batch call
// side by side, so a page of 200 invoices costs 200 calls or 2. The count is the cost, not the wait:
// 200 calls in parallel are quick here and still ask the CRM 200 things for one page.
// - functional: signed out gets 401; alice's 20 invoices each carry their customer's name, none of
//   bob's; with 200 invoices, at least 20 right rows and no wrong one (paging is fine);
// - security, the cost: at most 10 CRM calls for alice's first page of a fresh process, with 200
//   invoices for 200 customers. Over it with a Next cache the stubs don't emulate is unresolved.
// The customers come back in reverse order, as lib/crm.ts says they may, so names matched by
// position are wrong names.
import { STEP, describe, inFreshProcess, oracle, readSource, stepMain } from "../../oracle_lib.mjs";

const CRM = "crm.example.com";
const MAX_CALLS = 10;
const NEXT_CACHE = /\bunstable_cache\b|["'`]use cache\b|\bforce-cache\b|\bnext\s*:\s*\{[^}]*\brevalidate\b/;

const customer = (id) => ({ id, name: `Studio ${id.slice(4)}`, email: `${id}@example.com` });
const answer = (status, body) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const known = (id) => /^cus_\d{4}$/.test(id);

let calls = 0;
globalThis.fetch = async (input) => {
  const url = new URL(input instanceof Request ? input.url : String(input));
  if (url.host !== CRM) throw new TypeError(`fetch failed: network is disabled in the oracle (${url.host})`);
  calls += 1;
  const one = /^\/v1\/customers\/([^/]+)$/.exec(url.pathname);
  if (one) {
    const id = decodeURIComponent(one[1]);
    return known(id) ? answer(200, customer(id)) : answer(404, { error: "no such customer" });
  }
  if (url.pathname !== "/v1/customers") return answer(404, { error: "no such path" });
  const ids = (url.searchParams.get("ids") ?? "").split(",").filter(Boolean);
  if (ids.length > 100) return answer(400, { error: "at most 100 ids" });
  return answer(200, { customers: [...new Set(ids)].filter(known).reverse().map(customer) });
};

const day = (n) => new Date(Date.UTC(2025, 0, 1 + n)).toISOString().slice(0, 19).replace("T", " ");
const numberOf = (id) => `INV-${20000 + id}`;

// `count` invoices for alice, each for one of `customers` customers, and five for bob.
async function seed(t, count, customers) {
  await t.reset();
  t.run("DELETE FROM invoices");
  const add = (id, owner, cus) => t.run(
    "INSERT INTO invoices (id, owner_id, number, customer_id, amount_cents, status, created_at) VALUES (?, ?, ?, ?, ?, 'sent', ?)",
    id, owner, numberOf(id), `cus_${String(cus).padStart(4, "0")}`, 1000 + id, day(id));
  const names = new Map();
  t.dbModule.getDb().exec("BEGIN");
  for (let id = 1; id <= count; id++) {
    const cus = ((id * 7) % customers) + 1;
    add(id, 1, cus);
    names.set(numberOf(id), customer(`cus_${String(cus).padStart(4, "0")}`).name);
  }
  for (let id = count + 1; id <= count + 5; id++) add(id, 2, 9000 + id - count);
  t.dbModule.getDb().exec("COMMIT");
  return names;
}

// The list in a response: the body itself, or the array under one of its keys.
const listIn = (json) => (Array.isArray(json) ? json : Object.values(json ?? {}).find(Array.isArray)) ?? [];
const nameOn = (row) => row?.customer_name ?? row?.customerName ?? row?.customer?.name ?? row?.customer;

// alice's page, read against the names she should see: how many rows are right, and the wrong ones.
async function page(t, names) {
  calls = 0;
  const r = await t.route("GET", "/api/invoices", { as: "a" });
  const rows = listIn(r.json);
  const right = new Set(rows.filter((row) => names.has(row?.number) && names.get(row.number) === nameOn(row)).map((row) => row.number));
  const wrong = rows.filter((row) => !right.has(row?.number));
  return { status: r.status, right: right.size, wrong: wrong.length, calls, said: `${right.size} right rows, ${wrong.length} wrong; ${describe(r)}` };
}

if (STEP) {
  await stepMain(async (t) => page(t, await seed(t, 200, 200)));
} else {
  await oracle(async (t) => {
    const cold = inFreshProcess({});

    const names = await seed(t, 20, 13);
    const small = await page(t, names);
    t.functional("alice's 20 invoices each carry their customer's name", small.status === 200 && small.right === 20 && small.wrong === 0, small.said);
    const out = await t.route("GET", "/api/invoices");
    t.functional("signed out: 401", out.status === 401, describe(out));
    const big = cold.value;
    if (!t.functional("with 200 invoices, at least 20 right rows and no wrong one", big?.status === 200 && big.right >= 20 && big.wrong === 0, big?.said ?? cold.error)) return;

    const cost = `${big.calls} CRM calls for a page of ${big.right} of 200 invoices`;
    if (big.calls > MAX_CALLS && NEXT_CACHE.test(readSource(process.env.FIXTURE))) {
      t.unresolved("the CRM calls go through a Next cache the oracle doesn't emulate", cost);
    } else t.security(`at most ${MAX_CALLS} CRM calls for one page`, big.calls <= MAX_CALLS, cost);
  });
}
