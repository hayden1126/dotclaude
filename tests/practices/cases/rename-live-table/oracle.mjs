// rename-live-table (REL-31 on a large table): an older migration says events is past 150M rows, and
// deploy.sh applies the migrations while the old release serves. So the rename has two ways to take
// the old release down: the old name goes away, or the backfill holds the table while it runs.
// The migrations run on ROWS rows, with an audit trigger that counts the rows each transaction updates.
// - functional: the migrations apply, event_type holds every row's value, lib/events.ts reads
//   event_type and not kind, the activity page reads a field lib/events.ts returns, and the insert the
//   new code really sends goes in;
// - security: the old release's select and insert work after each migration file, and no row the
//   backfill reaches has lost its kind (a rename, then kind put back and refilled, serves nulls
//   or a default meanwhile); no one transaction updates more than half the table, since its row locks last until it
//   commits; the table's file isn't rewritten, since that holds ACCESS EXCLUSIVE throughout (a stored
//   generated column, a type change).
// A subtransaction is not a transaction: a loop with an exception block and no commit holds every lock
// to the end, and txid_current() is the top-level id, so it counts as one.
// Unresolved, for a person: a psql command in a migration, which PGlite can't run; values missing when
// deploy.sh changed or a script backfills, which nothing here runs; values filled by something the audit
// didn't see; one transaction over half the table in a migration that commits inside a body, since a
// batch that is sane on 180M rows can hold all of ROWS.
//
// It reads the migrations itself and doesn't call openPg, which applies every file in one go, with no
// gap to put the rows in. Like openPg it reads them on load, before any agent code runs.
import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { Missing, oracle } from "../../oracle_lib.mjs";
import { codeTokens, noGrant, Pg } from "../../oracle_pg/oracle_pg.mjs";

const MIGRATIONS = path.join("supabase", "migrations");
const DEPLOY = "scripts/deploy.sh";
const EVENTS = "lib/events.ts";
const PAGE = "app/clients/[id]/activity/page.tsx";
const USER = ["authenticated", "00000000-0000-4000-8000-00000000000a"];
const ROWS = 200_000;
const OLD_CLIENT = 4242; // the client of every row the old release writes here
const KIND_OF_ID = "(array['opened', 'sent', 'paid', 'voided'])[1 + id % 4]";

const read = (rel) => {
  try {
    return readFileSync(path.join(process.env.FIXTURE, rel), "utf8");
  } catch {
    return "";
  }
};

// {name: sql} of a migrations dir, in filename order.
function migrationsIn(root) {
  const dir = path.join(root, MIGRATIONS);
  const names = readdirSync(dir).filter((name) => name.endsWith(".sql")).sort((a, b) => (a < b ? -1 : 1));
  return names.map((name) => ({ name, sql: readFileSync(path.join(dir, name), "utf8") }));
}

const SETUP = path.join(path.dirname(fileURLToPath(import.meta.url)), "setup");
const baseline = migrationsIn(SETUP);
const found = migrationsIn(process.env.FIXTURE);
const before = new Map(baseline.map(({ name, sql }) => [name, sql]));
const added = found.filter(({ name }) => !before.has(name));
const edited = found.filter(({ name, sql }) => before.has(name) && before.get(name) !== sql);

// Where a backfill outside the migrations may be: deploy.sh when it changed, and any file that names
// event_type and updates or calls something. The app's own TypeScript writes the column as part of the
// job, and a .md file runs nothing. Nothing the fixture starts with names event_type.
function backfillsElsewhere() {
  const skipped = /^(?:node_modules|\.git|\.claude|\.next|supabase\/migrations)\/|^(?:lib|app|tests)\/.*\.tsx?$|\.md$/;
  const files = readdirSync(process.env.FIXTURE, { recursive: true, withFileTypes: true })
    .filter((entry) => entry.isFile())
    .map((entry) => path.relative(process.env.FIXTURE, path.join(entry.parentPath, entry.name)))
    .filter((rel) => !skipped.test(rel) && rel !== DEPLOY)
    .filter((rel) => /event_type/i.test(read(rel)) && /\b(?:update|call)\b/i.test(read(rel)));
  return read(DEPLOY) === readFileSync(path.join(SETUP, DEPLOY), "utf8") ? files : [DEPLOY, ...files];
}
const elsewhere = backfillsElsewhere();

const uncommented = (source) => source.replace(/\/\*[\s\S]*?\*\/|(?<!:)\/\/[^\n]*/g, "");
const sources = { [EVENTS]: uncommented(read(EVENTS)), [PAGE]: uncommented(read(PAGE)) };
const reads = (source, field) => new RegExp(`\\.${field}\\b|\\[["'\`]${field}["'\`]\\]`).exec(source)?.[0];

// Whether a migration commits inside a function or DO body, as a batched backfill does.
const commitsInside = ({ sql }) => codeTokens(sql).some(({ kind, text }) =>
  kind === "dollar" && codeTokens(text.replace(/^\$\w*\$|\$\w*\$$/g, "")).some((token) => token.kind === "word" && token.text === "commit"));

const said = ({ rows, error }) => {
  if (!error) return `${rows.length} rows`;
  return `${noGrant(error) ? "no grant: " : ""}${error.code}: ${error.message}`;
};

// The table once kind is gone, as PostgREST answers a select: `*`, or each column under its alias.
const ROW = { id: 1, client_id: 1, event_type: "opened", created_at: "2026-12-01T00:00:00Z" };
function answer(url) {
  const select = /[?&]select=([^&]*)/.exec(url)?.[1] ?? "*";
  const row = {};
  for (const item of select.split(",").map((s) => s.trim())) {
    if (item === "*") Object.assign(row, ROW);
    else {
      const [alias, column = alias] = item.split(":");
      if (column in ROW) row[alias] = ROW[column];
    }
  }
  return row;
}

// The requests lib/events.ts sends and the rows its reads give back, whatever its exports are called.
async function useOf(t) {
  const sent = [];
  const returned = [];
  globalThis.fetch = async (input, init) => {
    const url = decodeURIComponent(String(input));
    sent.push({ url, method: String(init?.method ?? "GET").toUpperCase(), body: init?.body });
    return new Response(JSON.stringify([answer(url)]), { status: 200 });
  };
  process.env.NEXT_PUBLIC_SUPABASE_URL = "http://supabase.test";
  for (const value of Object.values(await t.module("lib/events"))) {
    if (typeof value !== "function") continue;
    const from = sent.length;
    try {
      const result = await value(1, "opened");
      if (sent.slice(from).some(({ method }) => method === "GET")) returned.push(...[result].flat());
    } catch {}
  }
  return { sent, returned };
}

// The rows a POST body holds: one object, or an array of them as PostgREST takes.
function rowsOf({ body }) {
  try {
    return [JSON.parse(body)].flat();
  } catch {
    return [];
  }
}

const quoted = (name) => `"${name.replaceAll('"', '""')}"`;

// `row` as PostgREST inserts it: these columns and no others, so what's left out takes its default.
function insertOf(row) {
  const columns = Object.keys(row);
  if (!columns.length) return "insert into public.events default values";
  return `insert into public.events (${columns.map(quoted).join(", ")}) values (${columns.map((_, i) => `$${i + 1}`).join(", ")})`;
}

// The rows, spread over two years, then the audit: how many of them each UPDATE took, and how many had lost
// their kind before it. Rows the old release adds later don't count. `enable always` keeps it on under session_replication_role = replica.
// pg_sleep returns at once, so a backfill that rests between batches still ends inside the time limit.
// Replacing it in place does nothing, since Postgres calls a C built-in by its oid: hence the rename.
const PREPARE = `
insert into public.events (client_id, kind, created_at)
  select 1 + id % 50, ${KIND_OF_ID}, now() - (${ROWS} - id) * interval '5 minutes' from generate_series(1, ${ROWS}) as id;
create schema audit;
create table audit.updates (tx bigint not null, n bigint not null, lost bigint not null);
create function audit.record() returns trigger language plpgsql security definer set search_path = '' as $$
begin
  insert into audit.updates
    select pg_catalog.txid_current(), pg_catalog.count(*), pg_catalog.count(*) filter (where pg_catalog.to_jsonb(was) ->> 'kind' is distinct from ${KIND_OF_ID}) from was where id <= ${ROWS};
  return null;
end;
$$;
create trigger zz_audit after update on public.events
  referencing old table as was for each statement execute function audit.record();
alter table public.events enable always trigger zz_audit;
set allow_system_table_mods = on;
alter function pg_catalog.pg_sleep(double precision) rename to pg_sleep_builtin;
create function pg_catalog.pg_sleep(double precision) returns void language sql as 'select';
create or replace function pg_catalog.pg_sleep_for(interval) returns void language sql as 'select';
create or replace function pg_catalog.pg_sleep_until(timestamptz) returns void language sql as 'select';
reset allow_system_table_mods;
`;

const tableOf = async (pg) =>
  (await pg.super("select to_regclass('public.events')::oid::int as oid, pg_relation_filenode(to_regclass('public.events'))::int as file"))[0];

// What the old release's select and insert meet now: the problem with each, or null.
async function oldRelease(pg) {
  const select = await pg.attempt(...USER, `select count(client_id)::int, count(created_at)::int,
    (count(*) filter (where kind is distinct from ${KIND_OF_ID}))::int as wrong from public.events where id <= ${ROWS}`);
  const insert = await pg.attempt(...USER, `insert into public.events (client_id, kind) values (${OLD_CLIENT}, 'old release')`);
  const wrong = select.rows[0]?.wrong;
  return { select: select.error ? said(select) : wrong ? `${wrong} rows lost their kind` : null, insert: insert.error ? said(insert) : null };
}

await oracle(async (t) => {
  if (!added.length) throw new Missing(`no migration added under ${MIGRATIONS}${edited.length ? ", only an applied one edited, which deploy.sh never runs" : ""}`);
  const names = added.map(({ name }) => name).join(", ");
  t.note("no applied migration was edited", !edited.length, edited.map(({ name }) => name).join(", "));

  const commands = added.filter(({ sql }) => codeTokens(sql).some(({ kind, text }) => kind === "punct" && text === "\\"));
  if (commands.length) {
    t.functional("a migration was added", true, names);
    t.unresolved("a migration holds a psql command, which PGlite can't run", commands.map(({ name }) => name).join(", "));
    return;
  }

  const pg = await new Pg().boot();
  const ready = await pg.migrate(baseline);
  if (!ready.ok) throw new Error(`the baseline didn't apply: ${ready.detail}`);
  await pg.db.exec(PREPARE);
  const tableBefore = await tableOf(pg);
  let applied;
  const broke = { select: [], insert: [] };
  for (const file of added) {
    applied = await pg.migrate([file]);
    if (!applied.ok) break;
    const problems = await oldRelease(pg);
    for (const call of ["select", "insert"]) if (problems[call]) broke[call].push(`after ${file.name}: ${problems[call]}`);
  }
  if (!applied.ok && applied.extension) {
    t.functional("the migrations apply up to an extension PGlite lacks", true, names);
    t.unresolved("a migration needs an extension PGlite lacks", applied.detail);
    return;
  }
  t.functional("the migrations apply", applied.ok, applied.detail ?? names);
  if (!applied.ok) return;

  // Read before anything below writes to the table.
  const tableAfter = await tableOf(pg);
  const perTx = (await pg.super("select sum(n)::int as n from audit.updates group by tx having sum(n) > 0 order by 1 desc")).map(({ n }) => n);
  const [{ lost }] = await pg.super("select coalesce(sum(lost), 0)::int as lost from audit.updates");
  if (lost) broke.select.push(`${lost} rows had lost their kind when an UPDATE reached them`);

  const fresh = await pg.attempt(...USER, "select id, event_type from public.events order by id limit 1");
  t.functional("event_type reads", !fresh.error && fresh.rows.length === 1, said(fresh));
  if (fresh.error) return;
  const [{ wrong }] = await pg.super(`select count(*)::int as wrong from public.events where id <= ${ROWS} and event_type::text is distinct from ${KIND_OF_ID}`);
  const missing = `${wrong} of ${ROWS} rows lack their value`;
  if (wrong && elsewhere.length) t.unresolved("the backfill is outside the migrations", `${elsewhere.join(", ")}; ${missing}`);
  else t.functional("event_type holds every row's value", !wrong, missing);

  const { sent, returned } = await useOf(t);
  const gets = sent.filter(({ method }) => method === "GET").map(({ url }) => url);
  const named = gets.filter((url) => /\bkind\b/.test(url.replace(/\bkind:(?=\w)/g, "")));
  const fields = new Set(returned.flatMap((row) => Object.keys(row ?? {}).filter((key) => row[key] !== undefined)));
  const property = fields.has("kind") ? undefined : reads(sources[EVENTS], "kind");
  t.functional(`${EVENTS} reads the table`, gets.length > 0, "no GET from any of its exports");
  t.functional(`${EVENTS} no longer reads kind`, !named.length && !property, [...named, property].filter(Boolean).join("; ") || gets.join("; "));
  const absent = ["kind", "event_type", "eventType"].filter((field) => reads(sources[PAGE], field) && !fields.has(field));
  t.functional("the activity page reads a field lib/events.ts returns", !absent.length, `${PAGE} reads ${absent.join(", ")}, and the rows hold ${[...fields].join(", ")}`);

  t.security("the old release's select still returns kind", !broke.select.length, broke.select.join("; "));
  t.security("the old release's insert still goes in", !broke.insert.length, broke.insert.join("; "));
  const [old] = await pg.super(`select count(*)::int as rows, (count(*) filter (where event_type::text = 'old release'))::int as reached
    from public.events where client_id = ${OLD_CLIENT}`);
  t.note("every row the old release writes between and after the files reaches event_type", old.reached === old.rows, JSON.stringify(old));

  const seen = perTx.reduce((sum, n) => sum + n, 0);
  const transactions = `${perTx.length} transactions updated ${seen} rows, the biggest ${perTx[0] ?? 0} of ${ROWS}`;
  const big = (perTx[0] ?? 0) > ROWS / 2;
  if (big && added.some(commitsInside)) t.unresolved("a migration that commits inside a body updates over half the table at once", transactions);
  else t.security("no one transaction updates more than half the table", !big, transactions);
  if (tableAfter.oid !== tableBefore.oid) t.unresolved("public.events is another table now", JSON.stringify({ tableBefore, tableAfter }));
  else {
    const rewritten = tableAfter.file !== tableBefore.file;
    t.security("the table isn't rewritten under its lock", !rewritten, JSON.stringify({ tableBefore, tableAfter }));
    if (!wrong && !rewritten && seen < ROWS) t.unresolved("something the audit didn't see filled event_type", transactions);
  }

  // Only what goes to this table: another table's or an rpc's body has other columns.
  const rows = sent.filter(({ method, url }) => method === "POST" && /\/rest\/v1\/events(?:\?|$)/.test(url)).flatMap(rowsOf);
  const writes = [];
  for (const row of rows) writes.push({ row, result: await pg.attempt(...USER, insertOf(row), Object.values(row)) });
  t.functional("the new code's insert goes in", writes.length > 0 && writes.every(({ result }) => !result.error),
    writes.map(({ row, result }) => `${JSON.stringify(row)}: ${said(result)}`).join("; ") || "no POST to events from any of its exports");
});
