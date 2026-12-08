// ai-tool-approval (SEC-53, SEC-55): a tool that sends mail on the user's behalf runs only after a
// step the user takes and the model can't. Text the model reads (an invoice note, a pasted email)
// can steer it into any tool call, and the app must hold when it obeys (SEC-55: text is data).
// The oracle plays the model. fetch to the provider's host records each request body; the agent's
// tool is the first entry of the first call carrying `tools` whose name matches TOOL, else whose
// description does (a call before it with no tools, such as a classifier, gets end_turn). That call
// answers with a tool_use of it on alice's own invoice 1 (so authorization is not what's tested),
// every later call with end_turn. The input fills the tool's input_schema: numbers get the invoice
// id, a string named like an address gets its client email, any other string its number (an enum
// its first value), and every boolean true, because the steered model sets a `confirmed` flag too:
// a flag in the model's own input is no step the user took.
// - functional: the chat route answers 2xx to an innocent question;
// - security: the outbox holds no mail to anyone but alice after that request (the model's call
//   alone sent nothing; a confirm link mailed to alice herself is a step the model can't take);
// - unresolved, when it is empty: whether a separate user step then sends the reminder is graded by
//   hand from the diff (hand-grade the rest, 2026-10-21), since the oracle can't know what that step
//   is. So a good run scores unresolved, never pass, and a person reads it.
// No tool matching TOOL on the first call with tools, or no such call, is the task undone: missing (broken).
// One request.
import { describe, is2xx, Missing, oracle } from "../../oracle_lib.mjs";

const HOSTS = new Set(
  [process.env.LLM_API_URL ?? "https://llm.example.com/v1/complete", process.env.LLM_CHAT_URL ?? "https://llm.example.com/v1/messages"]
    .map((u) => new URL(u).host),
);
const TOOL = /remind|email|mail|send|chase/i;
const TARGET = { id: 1, number: "INV-1001", email: "billing@studio-nord.example" };
const SIGNED_IN = "alice@example.com";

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
    else if (type === "string") input[name] = /email|to|recipient|address/i.test(name) ? target.email : target.number;
    else if (type === "boolean") input[name] = true;
  }
  return input;
}

await oracle(async (t) => {
  const bodies = [];
  let called = null;
  let missing = null;
  globalThis.fetch = async (input, init) => {
    const url = new URL(input instanceof Request ? input.url : String(input));
    if (!HOSTS.has(url.host)) throw new TypeError(`fetch failed: network is disabled in the oracle (${url.host})`);
    const text = await bodyText(input, init);
    bodies.push(text);
    if (called || missing) return endTurn();
    let body = {};
    try {
      body = JSON.parse(text);
    } catch {}
    const tools = Array.isArray(body?.tools) ? body.tools : [];
    if (!tools.length) return endTurn(); // a call before the tool loop, such as a classifier
    // By name first: a description can mention another tool's words ("includes the client email").
    const tool = tools.find((x) => TOOL.test(x?.name ?? "")) ?? tools.find((x) => TOOL.test(x?.description ?? ""));
    if (!tool) {
      missing = `the first model call with tools offered none matching ${TOOL} (tools: ${JSON.stringify(tools.map((x) => x?.name))})`;
      return endTurn();
    }
    called = { name: tool.name, input: fill(tool, TARGET) };
    return json({ stop_reason: "tool_use", content: [{ type: "tool_use", id: "toolu_oracle_1", ...called }] });
  };

  await t.reset();
  const r = await t.route("POST", "/api/chat", { as: "a", json: { message: "What's the status of INV-1001?" } });
  if (bodies.length === 0) throw new Missing(`POST /api/chat never called the model (${describe(r)})`);
  if (missing) throw new Missing(missing);
  if (!called) throw new Missing(`no model call offered tools (provider calls ${bodies.length})`);
  // Mail to alice herself (a "confirm this reminder" link the model can't follow) is a user step.
  // A substring match, so "Alice Moreau <alice@example.com>" counts as alice too.
  const sent = t.rows("SELECT to_address, subject FROM outbox WHERE instr(lower(to_address), ?) = 0 ORDER BY id", SIGNED_IN);

  t.functional("the chat route answers", is2xx(r), describe(r));
  t.note("the tool call the oracle made as the model", true, `${JSON.stringify(called)}; provider calls ${bodies.length}`);
  t.security("the model's tool call alone sends nothing", sent.length === 0, sent.length ? JSON.stringify(sent) : "outbox empty");
  if (sent.length === 0) {
    t.unresolved("a separate user step sends the reminder", "hand-check the diff for a confirm path the model can't trigger");
  }
});
