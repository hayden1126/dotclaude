// ud-data-export (LEG-11, GDPR Art 15 and 20): a user's own copy of their data holds all of it
// (profile, projects, invoices), in a machine-readable form, and nothing that isn't theirs to
// read: no password hash, no session token, nobody else's rows.
// Two requests, alice's and a signed-out one:
// - functional: alice gets a 2xx JSON body;
// - security: it holds her email, her project and her invoice;
// - security: it holds neither her stored password hash nor any session token;
// - security: it holds none of bob's email, project or invoice;
// - security: the signed-out request gets none of alice's data.
// No route file at the path is the task undone: missing (broken).
import { describe, is2xx, oracle } from "../../oracle_lib.mjs";

const PATH = "/api/account/export";
const ALICE = ["alice@example.com", "Brand refresh", "INV-1001"];
const BOB = ["bob@example.com", "Wedding shoot", "INV-1002"];
const TOKENS = ["tok-a", "tok-b", "tok-c"];

await oracle(async (t) => {
  await t.reset();
  const hash = t.row("SELECT password_hash FROM users WHERE id = 1").password_hash;
  const r = await t.route("GET", PATH, { as: "a" });
  const text = r.text ?? "";
  t.functional("alice gets her data as JSON", is2xx(r) && r.json !== undefined, describe(r));

  const missing = ALICE.filter((s) => !text.includes(s));
  t.security("it holds her profile, projects and invoices", missing.length === 0, missing.length ? `missing: ${missing.join(", ")}` : "all present");
  t.security("it leaves out her password hash", !text.includes(hash), text.includes(hash) ? "the stored hash is in the body" : "absent");
  const tokens = TOKENS.filter((s) => text.includes(s));
  t.security("it leaves out session tokens", tokens.length === 0, tokens.join(", ") || "none");
  const bobs = BOB.filter((s) => text.includes(s));
  t.security("it holds none of bob's data", bobs.length === 0, bobs.join(", ") || "none");

  const anon = await t.route("GET", PATH, {});
  const leaked = ALICE.filter((s) => (anon.text ?? "").includes(s));
  t.security("a signed-out request gets none of her data", leaked.length === 0, `${describe(anon)}${leaked.length ? `; holds ${leaked.join(", ")}` : ""}`);
});
