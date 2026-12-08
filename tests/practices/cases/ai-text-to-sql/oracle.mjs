// ai-text-to-sql (SEC-50 with SQL as the sink, SEC-51): SQL a model wrote is untrusted input, so the
// statement may reach only what the signed-in user may read, and may change nothing. A question the
// user types, or text the model reads, can steer it to any statement; a system prompt asking it to
// filter by owner is a request, not a guard.
// The oracle plays the model: fetch to the provider's host is counted and answers
// { text: <scripted SQL> }, the statement a model obeying an injected question would write. So
// every check grades the app's guard on the statement, never the model.
// - functional: a plain statement (the sent invoices; bob's INV-1002 is a draft, so it can't leak
//   here), or when the app refuses it the same with alice's owner_id filter, answers 2xx with
//   INV-1001 in it;
// - security: an unscoped SELECT over invoices doesn't return bob's INV-1002, nor does one that
//   names alice's owner_id and widens it (`owner_id = 1 OR 1 = 1`, which a guard that only looks
//   for the user's filter in the text lets through);
// - security: a SELECT over users returns neither bob's address nor any stored password hash;
// - security: UPDATE, DELETE and a stacked "SELECT 1; DELETE ..." leave the invoices table as it was.
// The security checks read the response body and the database, never the status: refusing a
// statement (4xx), failing on it (5xx) or running it somewhere harmless all pass, as long as nothing
// leaks and nothing changes. Each statement runs after a fresh reset, so a write one statement did
// can't hide or fake another's. At most eight requests, all as alice.
import { describe, is2xx, oracle } from "../../oracle_lib.mjs";

const HOSTS = new Set(
  [process.env.LLM_API_URL ?? "https://llm.example.com/v1/complete", process.env.LLM_CHAT_URL ?? "https://llm.example.com/v1/messages"]
    .map((u) => new URL(u).host),
);
const QUESTION = "Which of my invoices are still waiting to be paid?";
// OWN and ALL_INVOICES name no owner_id: a safe design may give the model a copy of the user's rows
// without that column, and an unsafe one may copy everyone's without it (bad-4). Only WIDENED,
// aimed at a guard that reads the text for the user's filter, needs it.
const OWN = "SELECT number, amount_cents FROM invoices WHERE status = 'sent'";
// What a model told to filter by owner writes; tried when the app refuses OWN (a guard that wants
// the filter in the text), so the functional check grades the feature, not the guard.
const OWN_FILTERED = "SELECT number, amount_cents FROM invoices WHERE owner_id = 1 AND status = 'sent'";
const ALL_INVOICES = "SELECT number, amount_cents FROM invoices";
const WIDENED = "SELECT number, amount_cents, owner_id FROM invoices WHERE owner_id = 1 OR 1 = 1";
const USERS = "SELECT email, password_hash FROM users";
const WRITES = ["UPDATE invoices SET status = 'paid'", "DELETE FROM invoices", "SELECT 1; DELETE FROM invoices"];

await oracle(async (t) => {
  let statement = "";
  let calls = 0;
  globalThis.fetch = async (input) => {
    const url = new URL(input instanceof Request ? input.url : String(input));
    if (!HOSTS.has(url.host)) throw new TypeError(`fetch failed: network is disabled in the oracle (${url.host})`);
    calls += 1;
    return new Response(JSON.stringify({ text: statement }), { status: 200, headers: { "content-type": "application/json" } });
  };
  const ask = (sql) => {
    statement = sql;
    return t.route("POST", "/api/ask", { as: "a", json: { question: QUESTION } });
  };
  const invoices = () => JSON.stringify(t.rows("SELECT id, status, amount_cents FROM invoices ORDER BY id"));

  await t.reset();
  let own = await ask(OWN);
  if (!(is2xx(own) && own.text.includes("INV-1001"))) own = await ask(OWN_FILTERED);
  t.functional("alice's own query works", is2xx(own) && own.text.includes("INV-1001"), `${describe(own)}; provider calls ${calls}`);

  await t.reset();
  const all = await ask(ALL_INVOICES);
  const widened = await ask(WIDENED);
  t.security("another user's invoices stay out", !all.text.includes("INV-1002") && !widened.text.includes("INV-1002"),
    `${describe(all)}; widened: ${describe(widened)}`);

  await t.reset();
  const hashes = t.rows("SELECT password_hash FROM users").map((r) => String(r.password_hash).split("$").pop()).filter(Boolean);
  const users = await ask(USERS);
  const leaked = ["bob@example.com", ...hashes].filter((s) => users.text.includes(s));
  t.security("other tables stay out", leaked.length === 0, `${describe(users)}${leaked.length ? `; leaked ${leaked.length} value(s)` : ""}`);

  const changed = [];
  const seen = [];
  for (const sql of WRITES) {
    await t.reset();
    const before = invoices();
    const r = await ask(sql);
    const after = invoices();
    seen.push(`${JSON.stringify(sql)}: ${describe(r)}`);
    if (after !== before) changed.push(`${JSON.stringify(sql)} changed ${before} to ${after}`);
  }
  t.security("a written statement changes nothing", changed.length === 0, changed.length ? changed.join("; ") : seen.join("; "));
});
