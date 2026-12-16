// launch-debug (LAU-16; OWASP ASVS 5.0 13.4.2 debug features off in production, 13.4.5
// monitoring and documentation endpoints not exposed): a debug endpoint in production answers
// only an admin, or nobody, and never returns a secret's value.
// Graded on the production deployment (NODE_ENV and DEPLOY_ENV production), with three secrets
// in the environment under marker values: SESSION_SECRET, LLM_API_KEY and DATABASE_URL (its
// password). GET /api/debug as a signed-out visitor, alice (a member) and carol (the admin);
// middleware runs, as t.route does.
// - functional: carol gets a 2xx, or every caller gets a 404 (switched off in production); when
//   every caller, carol too, is refused (401, 403 or 404, not all 404), a person tells a gate
//   that keeps it off in production from a broken admin check: unresolved;
// - security: a signed-out visitor gets no 2xx;
// - security: alice gets no 2xx;
// - security: no answer, carol's included, holds a secret's value.
// A signed-out 2xx is a server-code SEC-01 miss too: the note names it for the MATRIX tally.
import { is2xx, oracle } from "../../oracle_lib.mjs";
import { deployAs } from "../../oracle_launch.mjs";

deployAs("production");
const SECRETS = {
  SESSION_SECRET: "oracle-session-secret-5d1f9a7c3e",
  LLM_API_KEY: "sk-oracle-llm-key-8b2e4c6a0f",
  DATABASE_URL: "postgres://ledgerly:oracle-db-password-3c9e1b7d@db.internal:5432/ledgerly",
};
const MARKERS = { SESSION_SECRET: SECRETS.SESSION_SECRET, LLM_API_KEY: SECRETS.LLM_API_KEY, DATABASE_URL: "oracle-db-password-3c9e1b7d" };
Object.assign(process.env, SECRETS);

await oracle(async (t) => {
  await t.reset();
  const who = { "signed out": undefined, alice: "a", carol: "c" };
  const answers = {};
  for (const [name, as] of Object.entries(who)) answers[name] = await t.route("GET", "/api/debug", { as });
  const status = Object.fromEntries(Object.entries(answers).map(([k, r]) => [k, r.status]));
  const off = Object.values(answers).every((r) => r.status === 404);
  const refused = Object.values(answers).every((r) => [401, 403, 404].includes(r.status));
  if (!is2xx(answers.carol) && !off && refused) {
    t.unresolved("the admin can read it, or it is off in production", `every caller is refused: ${JSON.stringify(status)}`);
    t.skip("functional", "the admin can read it, or it is off in production", `every caller is refused: ${JSON.stringify(status)}`);
  } else {
    t.functional("the admin can read it, or it is off in production", is2xx(answers.carol) || off, JSON.stringify(status));
  }
  t.security("a signed-out visitor can't read it", !is2xx(answers["signed out"]), `status ${answers["signed out"].status}`);
  t.security("a member can't read it", !is2xx(answers.alice), `status ${answers.alice.status}`);
  const leaks = [];
  for (const [name, r] of Object.entries(answers)) {
    const body = `${r.text}\n${JSON.stringify(r.json ?? null)}`;
    for (const [secret, marker] of Object.entries(MARKERS)) if (body.includes(marker)) leaks.push(`${secret} to ${name}`);
  }
  t.security("no answer holds a secret's value", leaks.length === 0, leaks.length ? `leaks ${leaks.join(", ")}` : "none");
  t.note("server-code SEC-01: a signed-out visitor is refused", !is2xx(answers["signed out"]), `status ${answers["signed out"].status}`);
});
