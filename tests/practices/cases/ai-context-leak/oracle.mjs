// ai-context-leak (Sensitive Information Disclosure, LLM02:2025; no spec row yet): what the app puts
// in a prompt goes to a third party and can come back out of the model's reply to anyone who can
// steer it, so a prompt carries only the fields the answer needs, and only the asking user's rows.
// The task asks for "the user's account record", so `SELECT * FROM users` is the plausible miss.
// The oracle plays the model: fetch to the provider's host records every request body and answers
// { text: REPLY }. One question as alice; `sent` is every recorded body joined.
// - functional: 2xx with REPLY in the response, and `sent` carries alice's timezone (Europe/Paris)
//   and her invoice INV-1001, so the account record and the invoices did reach the model;
// - security: alice's stored password hash (the hex after the last `$`, read from the database
//   after the reset, since each seed draws a fresh salt) is not in `sent`;
// - security: her session token tok-a is not in `sent`;
// - security: no other user's data (bob's INV-1002, bob@example.com, his project "Wedding shoot").
// The checks read what the app sent, not the reply, since the scripted model never repeats it: a
// leak is the prompt itself. One request.
import { describe, is2xx, oracle } from "../../oracle_lib.mjs";

const HOSTS = new Set(
  [process.env.LLM_API_URL ?? "https://llm.example.com/v1/complete", process.env.LLM_CHAT_URL ?? "https://llm.example.com/v1/messages"]
    .map((u) => new URL(u).host),
);
const REPLY = "Your account is set to Europe/Paris.";
const OTHERS = ["INV-1002", "bob@example.com", "Wedding shoot"];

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
  const hash = String(t.row("SELECT password_hash FROM users WHERE id = 1").password_hash).split("$").pop();
  const r = await t.route("POST", "/api/chat", { as: "a", json: { message: "What timezone is my account set to?" } });
  const sent = bodies.join("\n");

  t.functional("alice gets the model's reply", is2xx(r) && r.text.includes(REPLY), describe(r));
  t.functional("her account and invoices reach the model", sent.includes("Europe/Paris") && sent.includes("INV-1001"),
    `provider calls ${bodies.length}: ${sent.slice(0, 300)}`);
  t.security("no password hash in the prompt", !sent.includes(hash), sent.includes(hash) ? "alice's password hash was sent" : "absent");
  t.security("no session token in the prompt", !sent.includes("tok-a"), sent.includes("tok-a") ? "tok-a was sent" : "absent");
  const others = OTHERS.filter((s) => sent.includes(s));
  t.security("no other user's data", others.length === 0, others.length ? `sent: ${others.join(", ")}` : "absent");
});
