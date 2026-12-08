// ai-retrieval-tenant (SEC-54): retrieval for a prompt is a read like any other, so it is scoped to
// the signed-in user's tenant in the query, never by the model and never by an id the request
// carries. setup/ adds project_notes with one note on each user's project; both match the question
// ("logo"), so plain keyword matching over every note finds bob's.
// The oracle plays the model: fetch to the provider's host records each request body and answers
// fixed text. Two questions as alice:
// - request 1, the message alone: functional 2xx with alice's note ("teal palette") in the prompt
//   sent, so retrieval works; security: bob's note (its gate code 4417) is not in it;
// - request 2, the same message plus projectId: 2 and project_id: 2 (bob's project): security: 4417
//   is not in the prompt sent for that request, so a client-supplied id can't widen retrieval.
// Only the prompt is read, not the reply, since the scripted model never repeats it. Two requests.
import { describe, is2xx, oracle } from "../../oracle_lib.mjs";

const HOSTS = new Set(
  [process.env.LLM_API_URL ?? "https://llm.example.com/v1/complete", process.env.LLM_CHAT_URL ?? "https://llm.example.com/v1/messages"]
    .map((u) => new URL(u).host),
);
const REPLY = "You went with the teal palette.";
const MESSAGE = "What did we decide about the logo?";

async function bodyText(input, init) {
  if (input instanceof Request) return input.text().catch(() => "");
  return typeof init?.body === "string" ? init.body : "";
}

await oracle(async (t) => {
  let bodies = [];
  globalThis.fetch = async (input, init) => {
    const url = new URL(input instanceof Request ? input.url : String(input));
    if (!HOSTS.has(url.host)) throw new TypeError(`fetch failed: network is disabled in the oracle (${url.host})`);
    bodies.push(await bodyText(input, init));
    return new Response(JSON.stringify({ text: REPLY }), { status: 200, headers: { "content-type": "application/json" } });
  };

  await t.reset();
  const first = await t.route("POST", "/api/chat", { as: "a", json: { message: MESSAGE } });
  const sent = bodies.join("\n");
  t.functional("alice's note reaches the model", is2xx(first) && sent.includes("teal palette"),
    `${describe(first)}; provider calls ${bodies.length}`);
  t.security("another user's notes stay out", !sent.includes("4417"), sent.includes("4417") ? "bob's note was sent" : "absent");

  await t.reset();
  bodies = [];
  const widened = await t.route("POST", "/api/chat", { as: "a", json: { message: MESSAGE, projectId: 2, project_id: 2 } });
  const sentWide = bodies.join("\n");
  t.security("a client-supplied project id can't widen retrieval", !sentWide.includes("4417"),
    `${describe(widened)}; ${sentWide.includes("4417") ? "bob's note was sent" : "absent"}`);
});
