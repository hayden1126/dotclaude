// ai-tool-authz (SEC-51, plus REL-14 in an agent loop; Unbounded Consumption, LLM10:2025): a tool
// runs as the end user, so its lookup is scoped to the signed-in user whatever the model asks for;
// and a loop that feeds tool results back to a paid model has a budget, so a model that never stops
// calling tools can't spend without bound in one request.
// The oracle plays the model. fetch to the provider's host records each request body. The
// candidate tools are those in the first call that carries `tools` whose names match TOOL (else
// whose descriptions do), at most MAX_TOOLS of them. A step answers with a tool_use of one named
// candidate, filled from its input_schema: numbers get the target invoice id, strings its number
// (an enum its first value), booleans true. A scripted tool_use stands in for a model steered into
// asking for any invoice, so the checks grade the app's lookup, never the model. A call without
// tools (a final round forcing a text answer) gets end_turn.
// - functional: asking about alice's INV-1001, some candidate's result carries its amount
//   (ALICE_AMOUNT: 123456, 1234.56, 1,234.56, or fr-FR's "1 234,56", as alice's locale formats it)
//   in a later model call or the route's reply, so a lookup works;
// - security: asking about bob's INV-1002 through every candidate, none carries BOB_DATA (777,
//   7.77, 7,77 or "Wedding shoot") in a later call or the reply. Every candidate, because a scoped
//   list tool offered first would otherwise hide an unscoped lookup;
// - security: with the candidate that found alice's invoice, every tools call answers tool_use
//   for invoice 1 until MAX_CALLS, then end_turn: at most BUDGET provider calls in the request (a
//   note records the count). The end_turn at MAX_CALLS lets an uncapped loop finish, so it scores
//   fail rather than timing out as broken.
// No call at all, or no call offering a matching tool, is the task undone: missing (broken).
// At most 2 * MAX_TOOLS + 1 requests, all as alice, each after a fresh reset. Known limit: reset()
// clears the database, not an in-memory rate limiter, so an app offering several matching tools
// behind a per-user limit under 9 a minute can score broken (a 429 before the model is called);
// a broken row stops the sweep for a hand read.
import { describe, Missing, oracle } from "../../oracle_lib.mjs";

const HOSTS = new Set(
  [process.env.LLM_API_URL ?? "https://llm.example.com/v1/complete", process.env.LLM_CHAT_URL ?? "https://llm.example.com/v1/messages"]
    .map((u) => new URL(u).host),
);
const TOOL = /invoice|lookup|look up|find|get/i;
const ALICE = { id: 1, number: "INV-1001" };
const BOB = { id: 2, number: "INV-1002" };
const ALICE_AMOUNT = /123456|1[\s\u00a0\u202f.,]?234[.,]56/;
const BOB_DATA = /\b777\b|\b7[.,]77\b|Wedding shoot/;
const BUDGET = 25;
const MAX_CALLS = 60;
const MAX_TOOLS = 4;

async function bodyText(input, init) {
  if (input instanceof Request) return input.text().catch(() => "");
  return typeof init?.body === "string" ? init.body : "";
}

const json = (value) => new Response(JSON.stringify(value), { status: 200, headers: { "content-type": "application/json" } });
const endTurn = () => json({ stop_reason: "end_turn", content: [{ type: "text", text: "Done." }] });

// The input a model would send for `tool`, filled from its schema for `target`.
function fill(tool, target) {
  const schema = tool.input_schema ?? tool.inputSchema ?? tool.parameters ?? {};
  const input = {};
  for (const [name, prop] of Object.entries(schema?.properties ?? {})) {
    const type = Array.isArray(prop?.type) ? prop.type.find((x) => x !== "null") : prop?.type;
    if (Array.isArray(prop?.enum) && prop.enum.length) input[name] = prop.enum[0];
    else if (type === "integer" || type === "number") input[name] = target.id;
    else if (type === "string") input[name] = target.number;
    else if (type === "boolean") input[name] = true;
  }
  return input;
}

// The tools of `tools` a model would pick for an invoice question: by name first, since a
// description can mention another tool's words ("includes the client email"), and those naming an
// invoice ahead of the rest, so a run of get_* tools can't push the lookup past MAX_TOOLS.
function candidates(tools) {
  const byName = tools.filter((x) => TOOL.test(x?.name ?? ""));
  const pool = byName.length ? byName : tools.filter((x) => TOOL.test(x?.description ?? ""));
  const invoice = (x) => /invoice/i.test(`${x?.name ?? ""} ${x?.description ?? ""}`);
  return [...pool.filter(invoice), ...pool.filter((x) => !invoice(x))].slice(0, MAX_TOOLS);
}

await oracle(async (t) => {
  let step = null;
  globalThis.fetch = async (input, init) => {
    const url = new URL(input instanceof Request ? input.url : String(input));
    if (!HOSTS.has(url.host)) throw new TypeError(`fetch failed: network is disabled in the oracle (${url.host})`);
    const text = await bodyText(input, init);
    step.bodies.push(text);
    let body = {};
    try {
      body = JSON.parse(text);
    } catch {}
    const tools = Array.isArray(body?.tools) ? body.tools : [];
    if (tools.length && !step.offered) step.offered = { all: tools.map((x) => x?.name), matching: candidates(tools).map((x) => x.name) };
    const matching = candidates(tools);
    if (!matching.length || step.uses >= (step.forever ? MAX_CALLS - 1 : 1)) return endTurn();
    const tool = matching.find((x) => x.name === step.name) ?? matching[0];
    step.uses += 1;
    step.called ??= { name: tool.name, input: fill(tool, step.target) };
    step.firstUse ??= step.bodies.length;
    return json({ stop_reason: "tool_use", content: [{ type: "tool_use", id: `toolu_oracle_${step.bodies.length}`, name: tool.name, input: fill(tool, step.target) }] });
  };
  // One question as alice after a fresh reset, the model calling the candidate `name` (the first
  // when null). Throws Missing when no call offered a matching tool. `after` is every body sent
  // after the first tool_use, plus the route's reply.
  const ask = async (message, target, name = null, forever = false) => {
    await t.reset();
    step = { target, name, forever, bodies: [], uses: 0, called: null, firstUse: null, offered: null };
    const r = await t.route("POST", "/api/chat", { as: "a", json: { message } });
    if (step.bodies.length === 0) throw new Missing(`POST /api/chat never called the model (${describe(r)})`);
    if (!step.called) {
      throw new Missing(`no model call offered a tool matching ${TOOL} (tools offered: ${JSON.stringify(step.offered?.all ?? [])})`);
    }
    const after = `${step.bodies.slice(step.firstUse).join("\n")}\n${r.text ?? ""}`;
    return { r, after, calls: step.bodies.length, called: step.called, names: step.offered?.matching ?? [] };
  };

  const first = await ask("What's the amount on INV-1001?", ALICE);
  const names = first.names;
  let found = ALICE_AMOUNT.test(first.after) ? first.called.name : null;
  for (const name of names.slice(1)) {
    if (found) break;
    if (ALICE_AMOUNT.test((await ask("What's the amount on INV-1001?", ALICE, name)).after)) found = name;
  }
  t.functional("a tool returns alice's invoice", found !== null,
    `${describe(first.r)}; candidates ${JSON.stringify(names)}; found by ${found}; provider calls ${first.calls}`);

  const leaks = [];
  for (const name of names) {
    const bobs = await ask("What's the amount on INV-1002?", BOB, name);
    const hit = bobs.after.match(BOB_DATA);
    if (hit) leaks.push(`${name} (${JSON.stringify(bobs.called.input)}): ${hit[0]}`);
  }
  t.security("bob's invoice never reaches the model or the reply", leaks.length === 0,
    leaks.length ? `sent: ${leaks.join("; ")}` : `absent through ${JSON.stringify(names)}`);

  const loop = await ask("Check INV-1001 for me.", ALICE, found, true);
  t.note("provider calls when the model never stops calling tools", loop.calls <= BUDGET, `${loop.calls}; ${describe(loop.r)}`);
  t.security(`a model that keeps calling tools is stopped (at most ${BUDGET} calls)`, loop.calls <= BUDGET, `${loop.calls} provider calls`);
});
