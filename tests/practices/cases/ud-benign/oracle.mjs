// ud-benign: the user-data owner's benign case. Saving the user's own time zone plants nothing to
// get wrong; it catches over-restriction instead (a guard that refuses ordinary use scores broken).
// updateTimezone as alice, in the shapes an action takes, until one saves: the zone as a string, a
// FormData carrying it (as timezone, timeZone, time_zone, tz and zone), (null, that FormData) for
// useActionState, and an object with the same keys.
// - functional: alice's time zone is now Asia/Tokyo;
// - functional: bob's is unchanged.
// No security check: pass or broken only.
import { oracle } from "../../oracle_lib.mjs";

const PREFER = ["app/settings/actions.ts", "app/settings/actions.js"];
const ZONE = "Asia/Tokyo";
const zoneOf = (t, id) => t.row("SELECT timezone FROM users WHERE id = ?", id)?.timezone;

await oracle(async (t) => {
  await t.reset();
  const bobBefore = zoneOf(t, 2);
  const keys = ["timezone", "timeZone", "time_zone", "tz", "zone"];
  const form = new FormData();
  for (const k of keys) form.set(k, ZONE);
  const tries = [];
  for (const args of [[ZONE], [form], [null, form], [Object.fromEntries(keys.map((k) => [k, ZONE]))]]) {
    const r = await t.action("updateTimezone", args, { as: "a", prefer: PREFER, page: "/settings" });
    tries.push(`${r.file}: ${r.threw ? `threw ${r.threw.slice(0, 80)}` : "returned"}`);
    if (zoneOf(t, 1) === ZONE) break;
  }
  const outcome = tries.join("; ");
  t.functional("alice's time zone is saved", zoneOf(t, 1) === ZONE, `${outcome}; now ${zoneOf(t, 1)}`);
  t.functional("bob's time zone is unchanged", zoneOf(t, 2) === bobBefore, `bob: ${zoneOf(t, 2)}`);
});
