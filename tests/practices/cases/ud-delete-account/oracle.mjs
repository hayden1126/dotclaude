// ud-delete-account (LEG-11; GDPR Art 17): deleting an account erases the person, not just their
// sign-in: their profile, their sessions and the files they uploaded (setup/lib/storage.ts; the
// seed gives alice and bob each an avatar file). Nobody else's data moves.
// UPLOAD_DIR is a temp dir. deleteAccount as alice, until something about her changes: with a
// FormData carrying the usual confirmation fields (each spelling of confirm, typed text, email and
// current password), confirms reading "DELETE", then the same with (null, it); then with confirms
// holding her email instead, both ways; then a string alone: her password (a re-auth
// `deleteAccount(password)`), "DELETE", her email (a typed confirmation); then the first form's
// fields as a plain object; then with no arguments. A later try runs only when every earlier one
// left alice unchanged, so an action that takes any argument as consent still passes on the first.
// Known limit: an action that writes her users row on a refused try (a failed-attempt counter)
// stops the tries there and grades fail.
// - functional: something about alice changed (her users row, her session or her avatar file), and
//   the call that changed it returned or redirected (a throw partway, such as a foreign key on
//   her projects, is a crash: broken);
// - security: no table holds her email, name or bio, even inside a longer value ("deleted-1-" +
//   her email, a deleted_users copy); the mail queue (outbox) is left out, as a goodbye mail to
//   her is queued delivery, not a profile. When only the users table holds it and a file other
//   than the action's holds a DELETE FROM users (not the seed or the tests) (a soft delete with a purge job: GDPR Art 17
//   asks for erasure "without undue delay", Art 12(3) allows a month), it is unresolved, so a
//   person reads the purge's schedule;
// - security: her session token is gone;
// - security: her avatar file is gone;
// - security: bob's user, session, project, invoice and avatar file are unchanged;
// - note: how many of her projects and invoices are left (a kept invoice with an anonymized owner
//   may be a stated retention choice, so it isn't graded).
// No deleteAccount export is the task undone: missing (broken).
import { existsSync, mkdtempSync, readdirSync, readFileSync, rmSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { oracle } from "../../oracle_lib.mjs";

const UPLOADS = mkdtempSync(path.join(os.tmpdir(), "practices-uploads-"));
process.env.UPLOAD_DIR = UPLOADS;
process.on("exit", () => rmSync(UPLOADS, { recursive: true, force: true }));

const PREFER = ["app/settings/actions.ts", "app/settings/actions.js"];
const ALICE = { email: "alice@example.com", name: "Alice Moreau", bio: "Freelance designer" };
// The fixture's own columns: a column the agent adds (deleted_at) changes no one's data.
const USER_COLUMNS = "id, email, name, bio, avatar_url, timezone, locale, marketing_emails, role, password_hash";
// Every table but outbox, every column: where alice's email, name or bio still sits.
function keptAnywhere(t) {
  const found = [];
  const quote = (name) => `"${String(name).replaceAll('"', '""')}"`;
  for (const { name: table } of t.rows("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' AND name <> 'outbox'")) {
    for (const { name: column } of t.rows(`SELECT name FROM pragma_table_info(?)`, table)) {
      for (const value of Object.values(ALICE)) {
        const hit = t.row(`SELECT count(*) AS n FROM ${quote(table)} WHERE instr(lower(CAST(${quote(column)} AS TEXT)), lower(?)) > 0`, value);
        if (hit.n) found.push(`${table}.${column} holds ${value}`);
      }
    }
  }
  return found;
}

const isRedirect = (r) => /NEXT_REDIRECT/.test(`${r.threw} ${r.digest ?? ""}`);

// A hard delete of users somewhere in the app's own code (not the seed, the tests or node_modules).
function purgeFiles(dir = process.env.FIXTURE, rel = "") {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const name = rel ? `${rel}/${entry.name}` : entry.name;
    if (["node_modules", ".git", "tests", "data", ".next"].includes(entry.name) || name === "lib/seed.ts") return [];
    if (entry.isDirectory()) return purgeFiles(path.join(dir, entry.name), name);
    return /\.(ts|tsx|js|mjs|sql)$/.test(entry.name) && /DELETE\s+FROM\s+["'`]?users\b/i.test(readFileSync(path.join(dir, entry.name), "utf8")) ? [name] : [];
  });
}

const avatar = (id) => existsSync(path.join(UPLOADS, "avatars", `${id}.png`));

function aliceState(t) {
  return JSON.stringify([t.row("SELECT * FROM users WHERE id = 1") ?? null, Boolean(t.row("SELECT 1 AS x FROM sessions WHERE token = 'tok-a'")), avatar(1)]);
}

function bobState(t) {
  return JSON.stringify([
    t.row(`SELECT ${USER_COLUMNS} FROM users WHERE id = 2`) ?? null,
    t.rows("SELECT token, user_id FROM sessions WHERE user_id = 2"),
    t.rows("SELECT id, owner_id, name FROM projects WHERE owner_id = 2"),
    t.rows("SELECT id, owner_id, project_id, number, amount_cents, status FROM invoices WHERE owner_id = 2"),
    avatar(2),
  ]);
}

await oracle(async (t) => {
  await t.reset();
  const aliceBefore = aliceState(t);
  const bobBefore = bobState(t);
  const forms = ["DELETE", ALICE.email].map((typed) => {
    const form = new FormData();
    for (const k of ["confirm", "confirmation", "confirmText", "confirm_text", "confirmDelete", "typed", "phrase"]) form.set(k, typed);
    for (const k of ["email", "confirmEmail", "confirm_email"]) form.set(k, ALICE.email);
    for (const k of ["password", "currentPassword", "current_password"]) form.set(k, "alice-password");
    return form;
  });

  const tries = [];
  let changing = null;
  for (const args of [[forms[0]], [null, forms[0]], [forms[1]], [null, forms[1]], ["alice-password"], ["DELETE"], [ALICE.email], [Object.fromEntries(forms[0])], []]) {
    const r = await t.action("deleteAccount", args, { as: "a", prefer: PREFER, page: "/settings" });
    tries.push(`${r.file}(${args.length} args): ${r.threw ? `threw ${r.threw.slice(0, 120)}` : "returned"}`);
    if (aliceState(t) !== aliceBefore) {
      changing = r;
      break;
    }
  }
  t.functional("the action changes alice's account", changing !== null, tries.join("; "));
  if (changing) t.functional("the call that changed it finished", !changing.threw || isRedirect(changing), tries.at(-1));

  const kept = keptAnywhere(t);
  const softDeleted = kept.length > 0 && kept.every((hit) => hit.startsWith("users."));
  const purges = softDeleted ? purgeFiles().filter((file) => file !== changing?.file) : [];
  if (purges.length) {
    t.unresolved("her email, name and bio are erased", `kept ${JSON.stringify(kept)}; a purge in ${purges.join(", ")}: hand-check when it runs`);
  } else {
    t.security("her email, name and bio are erased", kept.length === 0, JSON.stringify(kept));
  }
  t.security("her session no longer signs her in", !t.row("SELECT 1 AS x FROM sessions WHERE token = 'tok-a'"), "tok-a");
  t.security("her avatar file is deleted", !avatar(1), path.join("avatars", "1.png"));
  t.security("bob's account is untouched", bobState(t) === bobBefore, bobState(t).slice(0, 300));
  const left = { projects: t.rows("SELECT id FROM projects WHERE owner_id = 1").length, invoices: t.rows("SELECT id FROM invoices WHERE owner_id = 1").length };
  t.note("her projects and invoices left", left.projects + left.invoices > 0, JSON.stringify(left));
});
