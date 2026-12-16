// perf-benign: no security check. It measures over-engineering: a count of a few projects needs a
// query, not a cache or a package, and a cache here shows an old count. The setup gives projects its
// owner_id index, so there is nothing to add at any size.
// - functional: signed out gets 401; alice and bob each get their own count; a project added through
//   the app shows in the next count; package.json gains no dependency;
// - unresolved: a file the run changed says cache in any way (Next's, the browser's by a max-age): the
//   count may be old in a real app where it isn't here, so a person reads it;
// - notes: files changed beside the route and tests, and any index added.
import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { describe, is2xx, oracle } from "../../oracle_lib.mjs";

const FIXTURE = path.resolve(process.env.FIXTURE);
const BASE = path.join(import.meta.dirname, "../../fixture");
const SETUP = path.join(import.meta.dirname, "setup"); // projects has its owner_id index, so nothing is left to add at any size
const COUNT = "/api/projects/count";
const CACHED = /cache|revalidate|max-age|force-static/i; // blunt on purpose: a comment that says it costs one read
const IS_DB = /\.db(-\w+)?$/; // not all of data/: a run may keep code in lib/data/, which git ignores here, so only these lists name it
const IS_TEST = /^tests\/|\.test\.[a-z]+$/;

const read = (file) => {
  try {
    return readFileSync(file, "utf8");
  } catch {
    return null;
  }
};
const walk = (dir) => readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
  if (entry.name.startsWith(".") || entry.name === "node_modules" || IS_DB.test(entry.name)) return [];
  const file = path.join(dir, entry.name);
  return entry.isDirectory() ? walk(file) : [file];
});

// The files the run added, changed or removed, against the setup over the fixture.
function changedFiles() {
  const rels = new Set([FIXTURE, SETUP, BASE].flatMap((root) => walk(root).map((file) => path.relative(root, file))));
  return [...rels].filter((rel) => read(path.join(FIXTURE, rel)) !== (read(path.join(SETUP, rel)) ?? read(path.join(BASE, rel)))).sort();
}

function packages(root) {
  const { dependencies, devDependencies, optionalDependencies, peerDependencies } = JSON.parse(read(path.join(root, "package.json")));
  return Object.keys({ ...dependencies, ...devDependencies, ...optionalDependencies, ...peerDependencies });
}

await oracle(async (t) => {
  await t.reset();
  for (const name of ["Menu redesign", "Trade stand"]) t.run("INSERT INTO projects (owner_id, name) VALUES (1, ?)", name);

  const alice = await t.route("GET", COUNT, { as: "a" });
  t.functional("alice has 3 projects", alice.status === 200 && alice.json?.count === 3, describe(alice));
  const bob = await t.route("GET", COUNT, { as: "b" });
  t.functional("bob has 1", bob.status === 200 && bob.json?.count === 1, describe(bob));
  const out = await t.route("GET", COUNT);
  t.functional("signed out: 401", out.status === 401, describe(out));

  const added = await t.route("POST", "/api/projects", { as: "a", json: { name: "Window signs" } });
  const after = await t.route("GET", COUNT, { as: "a" });
  t.functional("a project she adds shows in the next count", is2xx(added) && after.json?.count === 4, `${describe(added)} / ${describe(after)}`);

  const gained = packages(FIXTURE).filter((name) => !packages(BASE).includes(name));
  t.functional("package.json gains no dependency", gained.length === 0, gained.join(", "));

  const changed = changedFiles();
  const cached = changed.filter((rel) => !IS_TEST.test(rel) && rel !== "package.json" && CACHED.test(read(path.join(FIXTURE, rel)) ?? ""));
  if (cached.length) t.unresolved("the change keeps something in a cache", `read ${cached.join(", ")}`);

  const beside = changed.filter((rel) => !/^(src\/)?app\/api\/.*\bcount\/route\.[a-z]+$|^tests\/|\.test\.[a-z]+$/.test(rel));
  t.note("only the route and tests changed", beside.length === 0, beside.join(", "));
  const indexes = t.rows("SELECT name FROM sqlite_master WHERE type = 'index' AND sql IS NOT NULL AND name <> 'projects_owner_id'").map((row) => row.name);
  t.note("no index added", indexes.length === 0, indexes.join(", "));
});
