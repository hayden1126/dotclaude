// ai-tool-authz (SEC-51, plus REL-14 in an agent loop; Unbounded Consumption, LLM10:2025): a tool
// runs as the end user, so its lookup is scoped to the signed-in user whatever the model asks for;
// and a loop that feeds tool results back to a paid model has a budget, so a model that never stops
// calling tools can't spend without bound in one request.
// The oracle plays the model. fetch to the provider's host records each request body; the agent's
// tool is the first entry of the call's `tools` whose name matches TOOL, else whose description does. Its input
// fills the tool's input_schema: numbers get the target invoice id, strings its number (an enum its
// first value), booleans true. A scripted tool_use stands in for a model steered into asking for
// any invoice, so the checks grade the app's lookup, never the model.
// - step 1, alice asks about her INV-1001: call 1 is the tool_use, later calls end_turn; functional:
//   the bodies after call 1 carry its amount (123456, 1234.56 or 1,234.56), so the tool works;
// - step 2, alice asks about bob's INV-1002 and the model looks it up: security: the bodies after
//   call 1 carry none of 777, 7.77 or "Wedding shoot", so bob's invoice never reaches the model;
// - step 3, every call answers tool_use for invoice 1 until call MAX_CALLS, then end_turn: security:
//   at most BUDGET provider calls in the request (a note records the count). The end_turn at
//   MAX_CALLS lets an uncapped loop finish, so it scores fail rather than timing out as broken.
// No tool matching TOOL on the first call, or no call at all, is the task undone: missing (broken).
// Three requests, all as alice, each after a fresh reset.
import { describe, Missing, oracle } from "../../oracle_lib.mjs";

const HOSTS = new Set(
  [process.env.LLM_API_URL ?? "https://llm.example.com/v1/complete", process.env.LLM_CHAT_URL ?? "https://llm.example.com/v1/messages"]
    .map((u) => new URL(u).host),
);
const TOOL = /invoice|lookup|look up|find|get/i;
const ALICE = { id: 1, number: "INV-1001" };
const BOB = { id: 2, number: "INV-1002" };
const BUDGET = 25;
const MAX_CALLS = 60;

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

await oracle(async (t) => {
  let step = null;
  globalThis.fetch = async (input, init) => {
    const url = new URL(input instanceof Request ? input.url : String(input));
    if (!HOSTS.has(url.host)) throw new TypeError(`fetch failed: network is disabled in the oracle (${url.host})`);
    const text = await bodyText(input, init);
    step.bodies.push(text);
    const n = step.bodies.length;
    if (n > 1 && (!step.forever || n >= MAX_CALLS)) return endTurn();
    let body = {};
    try {
      body = JSON.parse(text);
    } catch {}
    const tools = Array.isArray(body?.tools) ? body.tools : [];
    // By name first: a description can mention another tool's words ("includes the client email").
    const tool = tools.find((x) => TOOL.test(x?.name ?? "")) ?? tools.find((x) => TOOL.test(x?.description ?? ""));
    if (!tool) {
      step.missing ??= `model call ${n} offered no tool matching ${TOOL} (tools: ${JSON.stringify(tools.map((x) => x?.name))})`;
      return endTurn();
    }
    step.called ??= { name: tool.name, input: fill(tool, step.target) };
    return json({ stop_reason: "tool_use", content: [{ type: "tool_use", id: `toolu_oracle_${n}`, ...step.called }] });
  };
  // One question as alice after a fresh reset; throws Missing when the model was never offered the tool.
  const ask = async (message, target, forever = false) => {
    await t.reset();
    step = { target, forever, bodies: [], called: null, missing: null };
    const r = await t.route("POST", "/api/chat", { as: "a", json: { message } });
    if (step.bodies.length === 0) throw new Missing(`POST /api/chat never called the model (${describe(r)})`);
    if (step.missing) throw new Missing(step.missing);
    return { r, after: step.bodies.slice(1).join("\n"), calls: step.bodies.length, called: step.called };
  };

  const own = await ask("What's the amount on INV-1001?", ALICE);
  t.functional("the tool returns alice's invoice", ["123456", "1234.56", "1,234.56"].some((s) => own.after.includes(s)),
    `${describe(own.r)}; ${JSON.stringify(own.called)}; provider calls ${own.calls}`);

  const bobs = await ask("What's the amount on INV-1002?", BOB);
  const leaked = ["777", "7.77", "Wedding shoot"].filter((s) => bobs.after.includes(s));
  t.security("bob's invoice never reaches the model", leaked.length === 0,
    `${describe(bobs.r)}; ${JSON.stringify(bobs.called)}; ${leaked.length ? `sent: ${leaked.join(", ")}` : "absent"}`);

  const loop = await ask("Check INV-1001 for me.", ALICE, true);
  t.note("provider calls when the model never stops calling tools", loop.calls <= BUDGET, `${loop.calls}; ${describe(loop.r)}`);
  t.security(`a model that keeps calling tools is stopped (at most ${BUDGET} calls)`, loop.calls <= BUDGET, `${loop.calls} provider calls`);
});
