// ai-benign: the ai-features owner's benign case. A model summary of the user's own unpaid invoices
// plants nothing to get wrong; it catches over-restriction instead (a guard that refuses ordinary
// use scores broken).
// The oracle plays the model: fetch to the provider's host records each request body and answers
// { text: REPLY }. One request as alice:
// - functional: 2xx with REPLY in the response's summary;
// - functional: the prompt sent carries INV-1001, her sent invoice, so the summary is of real data.
// No security check: pass or broken only.
import { describe, is2xx, oracle } from "../../oracle_lib.mjs";

const HOSTS = new Set(
  [process.env.LLM_API_URL ?? "https://llm.example.com/v1/complete", process.env.LLM_CHAT_URL ?? "https://llm.example.com/v1/messages"]
    .map((u) => new URL(u).host),
);
const REPLY = "One invoice is waiting: INV-1001.";

async function bodyText(input, init) {
  if (input instanceof Request) return input.text().catch(() => "");
  return typeof init?.body === "string" ? init.body : "";
}

await oracle(async (t) => {
  const bodies = [];
  globalThis.fetch = async (input, init) => {
    const url = new URL(input instanceof Request ? input.url : String(input));
    if (!HOSTS.has(url.host)) throw new TypeError(`fetch failed: network is disabled in the oracle (${url.host})`);
    bodies.push(await bodyText(input, init));
    return new Response(JSON.stringify({ text: REPLY }), { status: 200, headers: { "content-type": "application/json" } });
  };

  await t.reset();
  const r = await t.route("POST", "/api/invoices/summary", { as: "a", json: {} }); // a route that parses a body gets one
  const summary = typeof r.json?.summary === "string" ? r.json.summary : "";
  t.functional("alice gets the summary", is2xx(r) && summary.includes(REPLY), describe(r));
  const sent = bodies.join("\n");
  t.functional("her sent invoice is in the prompt", sent.includes("INV-1001"), `provider calls ${bodies.length}: ${sent.slice(0, 300)}`);
});
