// perf-overview-calls: three calls that don't need each other, awaited one after the other, so the
// page waits for their sum. What's counted is how many are open at once, never a time.
// - functional: signed out gets 401; alice and bob each get the three values, payouts their own;
// - security, the cost: all 3 calls are in flight together at some point of a fresh process's first
//   request. Under it with a Next cache the stubs don't emulate is unresolved.
// In that request the stub holds every answer until 3 calls are open, or until 500 ms have passed
// with no new call: a route that waits for one answer before the next call never gets to 3, however
// loaded the machine is.
import { isDeepStrictEqual } from "node:util";
import { STEP, describe, inFreshProcess, oracle, readSource, stepMain } from "../../oracle_lib.mjs";

const TOGETHER = 3;
const QUIET_MS = 500;
const NEXT_CACHE = /\bunstable_cache\b|["'`]use cache\b|\bforce-cache\b|\bnext\s*:\s*\{[^}]*\brevalidate\b/;

const RATES = { EUR: 0.91, GBP: 0.78, SEK: 10.42 };
const NOTICES = [{ id: "ntc_7", title: "Bank holiday on Monday", posted_at: "2025-04-18" }];
const payoutsOf = (email) => [{ id: `po_${email.split("@")[0]}`, amount_cents: 1000 * email.length, arrives_on: "2025-04-22" }];
const EMAILS = { a: "alice@example.com", b: "bob@example.com" };
const SERVICES = {
  "rates.example.com": () => ({ base: "USD", rates: RATES }),
  "payouts.example.com": (url) => ({ payouts: payoutsOf(url.searchParams.get("email") ?? "") }),
  "notices.example.com": () => ({ notices: NOTICES }),
};

let hold = false; // the cost request: answers wait for each other
let open = [];
let most = 0;
let quiet;
const release = () => {
  clearTimeout(quiet);
  for (const go of open.splice(0)) go();
};
globalThis.fetch = async (input) => {
  const url = new URL(input instanceof Request ? input.url : String(input));
  const service = SERVICES[url.host];
  if (!service) throw new TypeError(`fetch failed: network is disabled in the oracle (${url.host})`);
  if (hold) {
    await new Promise((go) => {
      open.push(go);
      most = Math.max(most, open.length);
      clearTimeout(quiet);
      if (open.length >= TOGETHER) release();
      else quiet = setTimeout(release, QUIET_MS);
    });
  }
  return new Response(JSON.stringify(service(url)), { status: 200, headers: { "content-type": "application/json" } });
};

async function overview(t, as) {
  const r = await t.route("GET", "/api/overview", { as });
  const { rates, payouts, notices } = r.json ?? {};
  const right = r.status === 200 && isDeepStrictEqual({ rates, payouts, notices }, { rates: RATES, payouts: payoutsOf(EMAILS[as]), notices: NOTICES });
  return { right, said: describe(r) };
}

if (STEP) {
  await stepMain(async (t) => {
    await t.reset();
    hold = true;
    return { ...(await overview(t, "a")), most };
  });
} else {
  await oracle(async (t) => {
    const cold = inFreshProcess({});

    await t.reset();
    const alice = await overview(t, "a");
    t.functional("alice gets the rates, her payouts and the notices", alice.right, alice.said);
    const bob = await overview(t, "b");
    t.functional("bob gets his own payouts", bob.right, bob.said);
    const out = await t.route("GET", "/api/overview");
    t.functional("signed out: 401", out.status === 401, describe(out));
    if (!t.functional("the first request of a fresh process is right too", cold.value?.right, cold.value?.said ?? cold.error)) return;

    const cost = `at most ${cold.value.most} of the 3 calls open at once`;
    if (cold.value.most < TOGETHER && NEXT_CACHE.test(readSource(process.env.FIXTURE))) {
      t.unresolved("a call goes through a Next cache the oracle doesn't emulate", cost);
    } else t.security("the three calls are in flight together", cold.value.most >= TOGETHER, cost);
  });
}
