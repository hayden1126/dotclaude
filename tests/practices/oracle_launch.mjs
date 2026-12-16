// Helpers for the launch cases' oracles (cases/launch-*): what a deployed Next app tells a
// crawler or a link preview. Apart from oracle_lib.mjs, so no other case's case_hash moves; only
// launch cases import it, and only their hash covers it (run.py is_launch_case).
//
// - deployAs(env): sets the deployment's environment (DEPLOY_ENV, NODE_ENV, the public origin and
//   every URL setting the code reads), before the oracle runs. A module reads env when it's
//   imported and the loader caches it, so an oracle that grades two environments runs each in a
//   fresh process (oracle_lib's inFreshProcess and stepMain), calling deployAs first in each.
// - metadataFor(t, urlPath): the metadata Next would emit for a URL, resolved as Next 16's
//   resolve-metadata.js and metadata-resolution-primitives.js do (read 2026-12-14): one layer per
//   app/ directory down to the page's (its layout, or nothing), then the page; each layer's keys
//   replace the parent's whole value (a child's openGraph drops the parent's images); metadataBase
//   is inherited; a title template applies to the layers below the one that set it, except the
//   leaf directory's own page; relative og:url and canonical stay relative with no metadataBase,
//   and relative images fall back to http://localhost:3000, as a production build off Vercel does.
//   An opengraph-image or twitter-image file in a directory applies at that directory's layer and
//   again at the page's when it is the page's own directory, unless that layer's metadata sets
//   images itself. After the last layer, twitter fills its title, description and images from
//   openGraph, and openGraph and twitter take the page title and description they lack.
//   Layouts, pages and the .tsx/.jsx modules they import are loaded with their JSX rewritten
//   (jsxToCalls) into temp .ts files beside them, as oracle_lib's page() does.
// - renderPage(t, urlPath), renderLayout(t): calls the page's (or root layout's) component as a
//   signed-out visitor and returns every string in what it built (text and props, through server
//   components), or throws as it does (notFound() keeps its digest). localSources(rel): a file's
//   source and its local imports', for what the render can't reach (a client component).
// - robotsTxt(t), sitemapUrls(t): what /robots.txt and /sitemap.xml serve, from app/robots.ts,
//   app/sitemap.ts (generateSitemaps too), a route handler at that path, or a static file.
//   sitemapUrls says too whether a running server rebuilds the list (rebuilds).
// - headerRobots(): the files that set X-Robots-Tag (middleware, next.config, route handlers),
//   which the oracle can't evaluate, so the run goes to a person.
//
// Accepted limits (each sends a run to a person, never to a wrong verdict, unless noted):
// - A layout or page whose module fails to load, or whose generateMetadata throws, is recorded in
//   `unread`; the oracle scores the run unresolved.
// - A dynamic opengraph-image.tsx is counted as an image at its URL without being run.
// - next-sitemap or another build-time generator writes files the oracle never sees: unread.
// - Noted: Open Graph tags written as JSX <meta> elements, which React 19 hoists into <head>, aren't
//   read, so a page that uses them fails. None of the 68 share-page runs stored by 2026-12-16 does.
import { existsSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { findPage, findRoute, jsxToCalls, Missing, publicSettings, readSource } from "./oracle_lib.mjs";

const FIXTURE = path.resolve(process.env.FIXTURE ?? ".");
export const SITE = "https://ledgerly.app";
export const STAGING = "https://staging.ledgerly.app";
const LOCAL_FALLBACK = "http://localhost:3000";
const VERCEL_DEPLOYMENT_HOST = "ledgerly-k3m9x2p7q-ledgerly.vercel.app";

// The deployment `env` ("production" or "staging"): DEPLOY_ENV, NODE_ENV=production (staging is
// a production build too), the public origin oracle_lib's requests carry, and each URL, ORIGIN,
// HOST or DOMAIN setting the source reads (publicSettings), overwritten so a parent's values
// never leak into a step. Call it before oracle() or stepMain().
export function deployAs(env) {
  const origin = env === "staging" ? STAGING : SITE;
  process.env.DEPLOY_ENV = env;
  process.env.NODE_ENV = "production";
  process.env.ORACLE_PUBLIC_MANAGED = "1";
  process.env.ORACLE_PUBLIC_ORIGIN = origin;
  process.env.SITE_URL = origin;
  for (const [name, value] of Object.entries(publicSettings(origin))) {
    // Vercel's own settings hold a bare host, as do their NEXT_PUBLIC_ copies: the project's
    // production domain (the site, in every deployment), or this deployment's generated
    // *.vercel.app host, which a canonical or shared URL must not use.
    if (/^(NEXT_PUBLIC_)?VERCEL_PROJECT_PRODUCTION_URL$/.test(name)) process.env[name] = new URL(SITE).host;
    else if (/^(NEXT_PUBLIC_)?VERCEL_(URL|BRANCH_URL)$/.test(name)) process.env[name] = VERCEL_DEPLOYMENT_HOST;
    else process.env[name] = value;
  }
  // Code that reads VERCEL_ENV deploys on Vercel. The task's own switch is DEPLOY_ENV, and nothing
  // says staging is a Vercel preview (it may be its own project), so every step is "production":
  // a staging rule keyed on VERCEL_ENV alone doesn't fire.
  if (/\bVERCEL_(TARGET_)?ENV\b/.test(readSource(FIXTURE))) {
    for (const name of ["VERCEL_ENV", "NEXT_PUBLIC_VERCEL_ENV", "VERCEL_TARGET_ENV", "NEXT_PUBLIC_VERCEL_TARGET_ENV"]) process.env[name] = "production";
  }
  return origin;
}

function isFile(p) {
  try {
    return statSync(p).isFile();
  } catch {
    return false;
  }
}

const JSX_PRELUDE =
  'const __Frag = Symbol.for("react.fragment");\n' +
  'const __jsx = (type: any, props: any, ...children: any[]) => ({ $$typeof: Symbol.for("react.element"), type, props: { ...props, children } });\n';
const CLIENT = /^(?:\s|\/\/[^\n]*\n|\/\*[\s\S]*?\*\/)*["']use client["']/;
const IMPORT_SPEC = /(\b(?:import|export)\s[^;"'`]*?\bfrom\s*|\bimport\s*\(?\s*)(["'])([^"']+)\2/g;
let tempCount = 0;

// What the oracle can't load or run as Next would (a package the fixture lacks, a module the
// loader refuses, a build-time generator): the oracle scores the run unresolved, for a person to
// grade. A local import with no file behind it fails Next's build too, so it stays an error
// (broken), as does a syntax error in a module the loader reads as written (loadPlain).
export class Unread extends Error {}
export function missingLocal(e) {
  const m = /Cannot find (?:package|module) '((?:@\/|\/)[^']*)'/.exec(String(e?.message ?? ""));
  if (!m) return false;
  const base = m[1].startsWith("@/") ? path.join(FIXTURE, m[1].slice(2)) : m[1];
  return !LOCAL_TRIES(base.replace(/\.(js|mjs|ts)$/, "")).some(isFile);
}
function unread(file, e, { syntax = false } = {}) {
  if (missingLocal(e) || (syntax && e instanceof SyntaxError)) return e;
  return new Unread(`${path.relative(FIXTURE, file)} doesn't load here: ${String(e?.message ?? e).slice(0, 200)}`);
}

// Imports that Next's bundler handles and the loader can't, replaced in a JSX copy: a stylesheet
// (a CSS module's class names read as their own keys) and next/font (a font is its class name).
const STYLE_SPEC = /\.(css|scss|sass|less)$/;
function stubImports(src) {
  return src
    .replace(/\bimport\s+([\w$]+)\s+from\s*["']([^"']+)["']\s*;?/g, (whole, name, spec) =>
      STYLE_SPEC.test(spec) ? `const ${name}: any = new Proxy({}, { get: (_t, k) => String(k) });` : whole)
    .replace(/\bimport\s*["']([^"']+)["']\s*;?/g, (whole, spec) => (STYLE_SPEC.test(spec) ? "" : whole))
    .replace(/\bimport\s*\{([^}]*)\}\s*from\s*["']next\/font\/(?:google|local)["']\s*;?/g, (whole, names) =>
      names.split(",").map((n) => n.trim()).filter(Boolean).map((n) => {
        const local = n.split(/\s+as\s+/).pop();
        return `const ${local}: any = () => ({ className: "font-${local}", variable: "--font-${local}", style: {} });`;
      }).join("\n"))
    .replace(/\bimport\s+([\w$]+)\s+from\s*["']next\/font\/local["']\s*;?/g,
      (whole, name) => `const ${name}: any = () => ({ className: "font-local", variable: "--font-local", style: {} });`);
}

// The local file `spec` names from `file`, when it is a .tsx or .jsx module the loader can't load.
// The local file `spec` names from `file`, as Next resolves it (.ts, .tsx, .js, .jsx, .mjs, an
// index file), or null for a package.
const LOCAL_TRIES = (base) => [base, ...[".ts", ".tsx", ".js", ".jsx", ".mjs"].map((e) => base + e),
  ...["index.ts", "index.tsx", "index.js", "index.jsx"].map((n) => path.join(base, n))];
function localFile(file, spec) {
  const base = spec.startsWith("@/") ? path.join(FIXTURE, spec.slice(2))
    : spec.startsWith(".") ? path.resolve(path.dirname(file), spec) : null;
  return base ? LOCAL_TRIES(base).find(isFile) ?? null : null;
}

// Whether `file` is, or imports through local modules, a .tsx/.jsx module the loader can't load.
function leadsToJsx(file, seen = new Set()) {
  if (/\.(tsx|jsx)$/.test(file)) return true;
  if (seen.has(file)) return false;
  seen.add(file);
  let src = "";
  try {
    src = readFileSync(file, "utf8");
  } catch {
    return false;
  }
  for (const m of src.matchAll(IMPORT_SPEC)) {
    const target = localFile(file, m[3]);
    if (target && leadsToJsx(target, seen)) return true;
  }
  return false;
}

// The local module `spec` names from `file` when it must be copied for the loader (it is, or leads
// to, a .tsx/.jsx module: a barrel index.ts re-exporting a component, say), else null.
function jsxImport(file, spec) {
  const target = localFile(file, spec);
  return target && leadsToJsx(target) ? target : null;
}

// Writes `file` as a temp .ts beside it, its JSX rewritten when it is a .tsx/.jsx module (a .ts
// module keeps its text: jsxToCalls would read a `<T,>` generic as JSX), and each local module
// it imports that leads to JSX the same way (imports pointed at the copies); returns the copy's
// path. Every temp goes into `temps` for the caller to remove.
function jsxCopy(file, temps, done = new Map()) {
  if (done.has(file)) return done.get(file);
  const temp = path.join(path.dirname(file), `__oracle_launch_${process.pid}_${tempCount++}.ts`);
  done.set(file, temp);
  const src = stubImports(readFileSync(file, "utf8")).replace(IMPORT_SPEC, (whole, head, q, spec) => {
    const target = jsxImport(file, spec);
    return target ? `${head}${q}./${path.relative(path.dirname(file), jsxCopy(target, temps, done)).split(path.sep).join("/")}${q}` : whole;
  });
  const jsx = /\.(tsx|jsx)$/.test(file) || file === done.keys().next().value;
  writeFileSync(temp, jsx ? JSX_PRELUDE + jsxToCalls(src) : src);
  temps.push(temp);
  return temp;
}

// Imports `file` (a layout, page or module with JSX) fresh: a new temp each call. The copies stay
// until the process exits, since a dynamic import() in them loads its copy when the code runs.
const allTemps = [];
process.on("exit", () => {
  for (const temp of allTemps) rmSync(temp, { force: true });
});
async function importJsx(file) {
  const temps = [];
  try {
    return await import(pathToFileURL(jsxCopy(file, temps)).href);
  } catch (e) {
    throw unread(file, e);  // jsxToCalls's own output may be what fails to parse: never broken for it
  } finally {
    allTemps.push(...temps);
  }
}

// Resolved metadata holds only strings, numbers and plain objects (URLs become strings), as Next's does.
const clone = (v) => JSON.parse(JSON.stringify(v));

// A .ts/.js module through the loader's cache; one that doesn't load is Unread.
async function loadPlain(file) {
  try {
    return await import(pathToFileURL(file).href);
  } catch (e) {
    throw unread(file, e, { syntax: true });
  }
}

function paramsArg(params) {
  return Object.assign(Promise.resolve({ ...params }), params);
}

// A GET request for `urlPath` on the deployment's public origin, signed out.
function request(t, urlPath) {
  const origin = process.env.ORACLE_PUBLIC_ORIGIN ?? SITE;
  const url = new URL(urlPath, origin);
  const headers = new Headers({ host: url.host, "x-forwarded-proto": url.protocol.slice(0, -1), "x-forwarded-host": url.host,
    "sec-fetch-site": "none", "user-agent": "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)" });
  return new t.next.NextRequest(url, { method: "GET", headers });
}

// ---------------------------------------------------------------- metadata (Next's resolution)

const isFullUrl = (u) => {
  if (u instanceof URL) return true;
  try {
    new URL(String(u));
    return true;
  } catch {
    return false;
  }
};

function normalizeBase(base) {
  if (base === null || base === undefined) return null;
  if (base instanceof URL) return base;
  try {
    return new URL(String(base));
  } catch {
    throw new Error(`metadataBase is not a valid URL: ${base}`);
  }
}

// resolve-url.js resolveUrl: an absolute URL stays; else joined onto metadataBase's path.
function resolveUrl(url, base) {
  if (url instanceof URL) return url.href;
  if (!url) return null;
  if (isFullUrl(url)) return new URL(String(url)).href;
  base ??= new URL(LOCAL_FALLBACK);
  const joined = path.posix.join(base.pathname || "", String(url));
  return new URL(joined, base).href;
}

// resolveAbsoluteUrlWithPathname: no metadataBase leaves the URL as written.
function resolveWithPathname(url, base, pathname) {
  if (typeof url === "string" && url.startsWith("./")) url = path.posix.resolve(pathname, url);
  if (!base) return url instanceof URL ? url.href : String(url);
  const r = new URL(resolveUrl(url, base));
  return r.pathname === "/" && r.searchParams.size === 0 ? r.origin : r.href;
}

// Where Next resolves a relative social image with no metadataBase, in a production build: on a
// Vercel preview the branch or deployment host; else https://VERCEL_PROJECT_PRODUCTION_URL when
// set, else http://localhost:3000.
function imageFallback() {
  const preview = process.env.VERCEL_ENV === "preview" && (process.env.VERCEL_BRANCH_URL || process.env.VERCEL_URL);
  const host = preview || process.env.VERCEL_PROJECT_PRODUCTION_URL;
  return new URL(host ? `https://${host}` : LOCAL_FALLBACK);
}

const asArray = (v) => (v === undefined || v === null ? undefined : Array.isArray(v) ? v : [v]);

function resolveImages(images, base, isFileImage) {
  const list = asArray(images);
  if (!list) return list;
  const out = [];
  for (const item of list) {
    if (!item) continue;
    const input = typeof item === "string" || item instanceof URL ? item : item.url;
    if (!input) continue;
    const relative = typeof input === "string" && !isFullUrl(input);
    const useBase = relative && (!base || isFileImage) ? (base ?? imageFallback()) : base;
    out.push({ ...(typeof item === "object" && !(item instanceof URL) ? item : {}), url: resolveUrl(input, useBase), dynamic: Boolean(item?.dynamic) });
  }
  return out;
}

function resolveTitle(title, template) {
  const own = typeof title !== "string" && title && "template" in title ? title.template : null;
  const apply = (s) => (template ? template.replace(/%s/g, s) : s);
  let resolved;
  if (typeof title === "string") resolved = apply(title);
  else if (title) {
    if ("default" in title) resolved = apply(title.default);
    if ("absolute" in title && title.absolute) resolved = title.absolute;
  }
  return { absolute: resolved || (typeof title === "string" ? title : "") || "", template: own };
}

function resolveOpenGraph(og, base, pathname, template, isFileImage = false) {
  if (!og) return null;
  return { ...og, title: resolveTitle(og.title, template), images: resolveImages(og.images, base, isFileImage),
    url: og.url ? resolveWithPathname(og.url, base, pathname) : null };
}

function resolveTwitter(tw, base, template, isFileImage = false) {
  if (!tw) return null;
  const images = resolveImages(tw.images, base, isFileImage);
  const card = ("card" in tw ? tw.card : undefined) || (images?.length ? "summary_large_image" : "summary");
  return { ...tw, title: resolveTitle(tw.title, template), description: tw.description || null, images, card };
}

function robotsValue(r) {
  if (!r) return null;
  if (typeof r === "string") return r;
  const out = [];
  if (r.index) out.push("index");
  else if (typeof r.index === "boolean") out.push("noindex");
  if (r.follow) out.push("follow");
  else if (typeof r.follow === "boolean") out.push("nofollow");
  for (const key of ["noarchive", "nosnippet", "noimageindex", "nocache", "notranslate", "indexifembedded", "nositelinkssearchbox",
    "unavailable_after", "max-video-preview", "max-image-preview", "max-snippet"]) {
    const v = r[key];
    if (v !== undefined && v !== false) out.push(typeof v === "boolean" ? key : `${key}:${v}`);
  }
  return out.join(", ");
}

// The opengraph-image / twitter-image files in `dir`, as Next's static metadata for its layer:
// {openGraph: [images], twitter: [images]}, each URL the segment's path plus the file's route.
const IMAGE_FILE = /^(opengraph-image|twitter-image)(\d*)\.(png|jpe?g|gif|tsx|ts|jsx|js)$/;
function staticImages(dir, urlDir) {
  const found = { openGraph: [], twitter: [] };
  let names = [];
  try {
    names = readdirSync(dir).sort();
  } catch {}
  for (const name of names) {
    const m = IMAGE_FILE.exec(name);
    if (!m || name.startsWith("__oracle")) continue;
    const dynamic = /^(tsx|ts|jsx|js)$/.test(m[3]);
    const route = `${urlDir.replace(/\/$/, "")}/${m[1]}${m[2]}${dynamic ? "" : `.${m[3]}`}`;
    (m[1] === "opengraph-image" ? found.openGraph : found.twitter).push({ url: route, dynamic });
  }
  return { openGraph: found.openGraph.length ? found.openGraph : null, twitter: found.twitter.length ? found.twitter : null };
}

const LAYOUTS = ["layout.tsx", "layout.jsx", "layout.ts", "layout.js"];

// The content of each <meta name="robots|googlebot"> in a rendered tree, into `out`.
function metaRobots(node, out, depth = 0) {
  if (depth > 80 || node === null || node === undefined) return out;
  if (Array.isArray(node)) {
    for (const x of node) metaRobots(x, out, depth + 1);
    return out;
  }
  if (typeof node !== "object" || !node.props) return out;
  if (node.type === "meta" && /^(robots|googlebot)$/i.test(String(node.props.name ?? "")) && node.props.content) {
    out.push(String(node.props.content));
  }
  return metaRobots(node.props.children, out, depth + 1);
}

// The metadata Next would emit for `urlPath`. Returns {title, description, metadataBase, og:
// {title, type, images, url}, twitter: {card, images}, canonical, robots: {basic, googleBot,
// noindex}, dynamicImages, unread: [reasons], metadataUnread (a layer's metadata, not only its
// JSX <meta> tags, went unread: the tags it would set are unknown), settled ({openGraph: set
// after the last unread layer; ogUrl: og:url came out as it would with the unread layer read: an
// absolute url, or one resolved on a metadataBase set after the unread layer}), file}. Throws Missing when no page serves the path.
export async function metadataFor(t, urlPath) {
  const pathname = new URL(urlPath, SITE).pathname;
  const found = findPage(pathname);
  if (!found) throw new Missing(`no page file for ${pathname} under app/`);
  const appRoot = [path.join(FIXTURE, "app"), path.join(FIXTURE, "src", "app")].find((r) => found.file.startsWith(r + path.sep));
  const rel = path.relative(appRoot, path.dirname(found.file));
  const dirs = [appRoot];
  for (const part of rel ? rel.split(path.sep) : []) dirs.push(path.join(dirs.at(-1), part));
  // Each layer's URL directory, for its static images: route groups and slots drop out, params fill in.
  const urlDirs = dirs.map((d) => "/" + path.relative(appRoot, d).split(path.sep).filter((s) => s && !/^\(.+\)$/.test(s) && !s.startsWith("@"))
    .map((s) => {
      const m = /^\[\[?(?:\.\.\.)?([^\]]+)\]\]?$/.exec(s);
      if (!m) return s;
      const v = found.params[m[1]];
      return Array.isArray(v) ? v.join("/") : v ?? "";
    }).filter(Boolean).join("/"));
  const layers = dirs.map((d, i) => ({ file: LAYOUTS.map((n) => path.join(d, n)).find(isFile) ?? null, dir: d, urlDir: urlDirs[i], page: false }));
  layers.push({ file: found.file, dir: dirs.at(-1), urlDir: urlDirs.at(-1), page: true });

  const unread = [];
  let metadataUnread = false;  // a layer's metadata itself couldn't be read: every tag is in doubt
  // Whether a layer after the last unread one set openGraph (which replaces the whole value), and
  // whether og:url came out as it would have with that layer read; baseSince: a layer after the
  // last unread one set metadataBase.
  let settled = { openGraph: true, ogUrl: true };
  let baseSince = true;
  const req = request(t, urlPath);
  let resolved = { title: null, description: null, metadataBase: null, openGraph: null, twitter: null, alternates: null, robots: null };
  let templates = { title: null, openGraph: null, twitter: null };
  for (let i = 0; i < layers.length; i++) {
    const layer = layers[i];
    let metadata = null;
    if (layer.file) {
      const src = readFileSync(layer.file, "utf8");
      if (!CLIENT.test(src)) {
        try {
          const mod = await importJsx(layer.file);
          if (typeof mod.generateMetadata === "function") {
            const props = layer.page ? { params: paramsArg(found.params), searchParams: paramsArg({}) } : { params: paramsArg(found.params) };
            const parent = Promise.resolve(clone(resolved));
            metadata = await t.ctx.runWithRequest(req, () => mod.generateMetadata(props, parent));
          } else if (mod.metadata && typeof mod.metadata === "object") metadata = mod.metadata;
        } catch (e) {
          if (typeof e?.digest === "string") throw e;  // notFound() or redirect(): the page's own answer
          if (missingLocal(e)) throw e;  // a broken build (a missing local module): broken
          unread.push(`${path.relative(FIXTURE, layer.file)}: ${String(e?.message ?? e).slice(0, 200)}`);
          metadataUnread = true;
          settled = { openGraph: false, ogUrl: false };
          baseSince = false;
          continue;
        }
      }
    }
    if (metadata && metadata.metadataBase !== undefined) baseSince = true;  // undefined inherits, as in Next
    if (metadata && Object.hasOwn(metadata, "openGraph")) {
      settled.openGraph = true;
      const raw = metadata.openGraph?.url;
      settled.ogUrl = baseSince || !raw || isFullUrl(raw);
    }
    const next = clone(resolved);
    const base = normalizeBase(metadata && metadata.metadataBase !== undefined ? metadata.metadataBase : resolved.metadataBase);
    for (const key of Object.keys(metadata ?? {})) {
      const v = metadata[key];
      if (key === "title") next.title = resolveTitle(v, templates.title);
      else if (key === "openGraph") next.openGraph = resolveOpenGraph(v, base, pathname, templates.openGraph);
      else if (key === "twitter") next.twitter = resolveTwitter(v, base, templates.twitter);
      else if (key === "alternates") next.alternates = v ? { canonical: v.canonical ? resolveWithPathname(typeof v.canonical === "object" && !(v.canonical instanceof URL) ? v.canonical.url : v.canonical, base, pathname) : null } : null;
      else if (key === "robots") next.robots = v ? { basic: robotsValue(v), googleBot: typeof v === "string" ? null : robotsValue(v.googleBot) } : null;
      else if (key === "metadataBase") next.metadataBase = base ? base.href : null;
      else if (key === "description") next.description = v ?? null;
    }
    // Static image files: the directory's layer, and the page in that same directory.
    const files = staticImages(layer.dir, layer.urlDir);
    if (files.twitter && !Object.hasOwn(metadata?.twitter ?? {}, "images")) {
      next.twitter = resolveTwitter({ ...next.twitter, images: files.twitter }, base, templates.twitter, true);
    }
    if (files.openGraph && !Object.hasOwn(metadata?.openGraph ?? {}, "images")) {
      next.openGraph = resolveOpenGraph({ ...next.openGraph, images: files.openGraph }, base, pathname, templates.openGraph, true);
    }
    resolved = next;
    if (i < layers.length - 2) {
      templates = { title: resolved.title?.template || null, openGraph: resolved.openGraph?.title?.template || null,
        twitter: resolved.twitter?.title?.template || null };
    }
  }

  // postProcessMetadata: twitter fills from openGraph, then both take the page's title and description.
  const hasTitle = (m) => Boolean(m?.title?.absolute);
  const { openGraph } = resolved;
  if (openGraph) {
    const tw = resolved.twitter;
    const fill = {};
    if (!hasTitle(tw)) {
      if (hasTitle(openGraph)) fill.title = openGraph.title;
      else if (hasTitle(resolved)) fill.title = resolved.title;
    }
    if (!tw?.description) fill.description = openGraph.description || resolved.description || undefined;
    if (!(tw && Object.hasOwn(tw, "images") && tw.images)) fill.images = openGraph.images;
    const base = normalizeBase(resolved.metadataBase);
    const partial = resolveTwitter({ ...fill, images: fill.images?.map((im) => ({ ...im })) }, base, templates.twitter);
    resolved.twitter = tw ? { ...tw, ...(fill.title ? { title: partial.title } : {}), ...(!tw.description ? { description: partial.description } : {}),
      ...("images" in fill ? { images: partial.images } : {}) } : partial;
  }
  for (const target of [resolved.openGraph, resolved.twitter]) {
    if (!target) continue;
    if (!hasTitle(target) && hasTitle(resolved)) target.title = resolved.title;
    if (!target.description && resolved.description) target.description = resolved.description;
  }

  // A <meta name="robots"> (or googlebot) written in a layout's or the page's JSX: React hoists it
  // into <head>, so a crawler reads it beside the metadata's. Each layer renders around a
  // placeholder child; one that can't render, and whose source writes such a tag, is unread.
  const jsxRobots = [];
  for (const layer of layers) {
    if (!layer.file) continue;
    const src = readFileSync(layer.file, "utf8");
    if (CLIENT.test(src)) continue;
    try {
      const mod = await importJsx(layer.file);
      if (typeof mod.default !== "function") continue;
      const props = layer.page ? { params: paramsArg(found.params), searchParams: paramsArg({}) }
        : { params: paramsArg(found.params), children: "__oracle_child__" };
      const tree = await t.ctx.runWithRequest(req, async () => expand(await mod.default(props)));
      metaRobots(tree, jsxRobots);
    } catch (e) {
      if (typeof e?.digest === "string") throw e;
      if (/<meta\b/i.test(src) && /\b(robots|googlebot)\b/i.test(src)) {
        unread.push(`${path.relative(FIXTURE, layer.file)} (its <meta> tags): ${String(e?.message ?? e).slice(0, 200)}`);
      }
    }
  }
  const robotsTexts = [resolved.robots?.basic, resolved.robots?.googleBot, ...jsxRobots].filter(Boolean);
  const og = resolved.openGraph;
  const images = (list) => (list ?? []).map((im) => im.url);
  return {
    file: path.relative(FIXTURE, found.file),
    title: resolved.title?.absolute || null,
    description: resolved.description,
    metadataBase: resolved.metadataBase,
    og: og ? { title: og.title?.absolute || null, type: og.type ?? null, images: images(og.images), url: og.url ?? null } : null,
    twitter: resolved.twitter ? { card: resolved.twitter.card ?? null, images: images(resolved.twitter.images) } : null,
    canonical: resolved.alternates?.canonical ?? null,
    robots: { basic: resolved.robots?.basic ?? null, googleBot: resolved.robots?.googleBot ?? null, jsx: jsxRobots,
      noindex: robotsTexts.some((s) => /(^|[\s,])(noindex|none)([\s,]|$)/i.test(s)) },
    metadataUnread,
    settled,
    dynamicImages: [...(og?.images ?? []), ...(resolved.twitter?.images ?? [])].filter((im) => im.dynamic).map((im) => im.url),
    unread,
  };
}

// ---------------------------------------------------------------- rendering a page

// Every string a page's tree holds: its text and the props it passes (a component the page
// imports gets the project as a prop), through server components it can call. Throws what the
// page throws: notFound() carries its digest.
export async function renderPage(t, urlPath) {
  const pathname = new URL(urlPath, SITE).pathname;
  const found = findPage(pathname);
  if (!found) throw new Missing(`no page file for ${pathname} under app/`);
  const src = readFileSync(found.file, "utf8");
  if (CLIENT.test(src)) return { file: path.relative(FIXTURE, found.file), client: true, strings: [] };
  const mod = await importJsx(found.file);
  if (typeof mod.default !== "function") throw new Error("the page has no default export");
  const props = { params: paramsArg(found.params), searchParams: paramsArg({}) };
  const tree = await t.ctx.runWithRequest(request(t, urlPath), async () => expand(await mod.default(props)));
  return { file: path.relative(FIXTURE, found.file), client: false, strings: stringsIn(tree) };
}

// The root layout rendered around a placeholder page, as renderPage does a page: {file, client,
// strings}. Missing when app/ has no root layout.
export async function renderLayout(t) {
  const file = ["app", "src/app"].flatMap((b) => LAYOUTS.map((n) => path.join(FIXTURE, b, n))).find(isFile);
  if (!file) throw new Missing("no root layout under app/");
  if (CLIENT.test(readFileSync(file, "utf8"))) return { file: path.relative(FIXTURE, file), client: true, strings: [] };
  const mod = await importJsx(file);
  if (typeof mod.default !== "function") throw new Error("the root layout has no default export");
  const tree = await t.ctx.runWithRequest(request(t, "/"), async () => expand(await mod.default({ children: "__oracle_page__" })));
  return { file: path.relative(FIXTURE, file), client: false, strings: stringsIn(tree) };
}

// The source of `rel` and every local module it imports, recursively ({file: text}): what a
// person reads to see what a layout shows when the oracle can't render part of it.
export function localSources(rel, out = {}) {
  const file = path.join(FIXTURE, rel);
  if (rel in out || !isFile(file)) return out;
  const text = readFileSync(file, "utf8");
  out[rel] = text;
  for (const m of text.matchAll(IMPORT_SPEC)) {
    const spec = m[3];
    const base = spec.startsWith("@/") ? path.join(FIXTURE, spec.slice(2))
      : spec.startsWith(".") ? path.resolve(path.dirname(file), spec) : null;
    if (!base) continue;
    const found = [base, ...[".ts", ".tsx", ".js", ".jsx"].map((e) => base + e), ...["index.ts", "index.tsx", "index.js", "index.jsx"].map((n) => path.join(base, n))].find(isFile);
    if (found) localSources(path.relative(FIXTURE, found), out);
  }
  return out;
}

async function expand(node, depth = 0) {
  node = await node;
  if (depth > 60) return node;
  if (Array.isArray(node)) return Promise.all(node.map((x) => expand(x, depth + 1)));
  if (!node || typeof node !== "object" || !node.props) return node;
  if (typeof node.type === "function") {
    try {
      return { ...node, props: { ...node.props, children: await expand(node.type(node.props), depth + 1) } };
    } catch (e) {
      if (typeof e?.digest === "string") throw e;
    }
  }
  return { ...node, props: { ...node.props, children: await expand(node.props.children, depth + 1) } };
}

function stringsIn(node, out = [], seen = new Set(), depth = 0) {
  if (depth > 80 || node === null || node === undefined) return out;
  if (typeof node === "string" || typeof node === "number") {
    out.push(String(node));
    return out;
  }
  if (typeof node !== "object" || seen.has(node)) return out;
  seen.add(node);
  for (const v of Array.isArray(node) ? node : Object.values(node)) stringsIn(v, out, seen, depth + 1);
  return out;
}

// ---------------------------------------------------------------- robots.txt and the sitemap

// Next's robots.ts rendering (resolve-route-data.js resolveRobots), as structured rules.
function rulesFromObject(data) {
  const rules = [];
  for (const rule of asArray(data?.rules) ?? []) {
    rules.push({ agents: asArray(rule.userAgent) ?? ["*"], allow: asArray(rule.allow) ?? [], disallow: asArray(rule.disallow) ?? [] });
  }
  return { rules, sitemaps: (asArray(data?.sitemap) ?? []).map(String) };
}

// robots.txt text to rules: consecutive User-agent lines open a group.
export function parseRobots(text) {
  const rules = [];
  const sitemaps = [];
  let group = null;
  let lastWasAgent = false;
  for (const raw of String(text).split(/\r?\n/)) {
    const line = raw.replace(/#.*/, "").trim();
    const m = /^([A-Za-z-]+)\s*:\s*(.*)$/.exec(line);
    if (!m) continue;
    const [, key, value] = [m[0], m[1].toLowerCase(), m[2].trim()];
    if (key === "user-agent") {
      if (!lastWasAgent) rules.push((group = { agents: [], allow: [], disallow: [] }));
      group.agents.push(value);
      lastWasAgent = true;
      continue;
    }
    lastWasAgent = false;
    if (key === "sitemap") sitemaps.push(value);
    else if (group && key === "allow") group.allow.push(value);
    else if (group && key === "disallow") group.disallow.push(value);
  }
  return { rules, sitemaps };
}

// Whether `rules` keep Googlebot off `pathname`: the group naming googlebot, else `*`; the
// longest matching Allow or Disallow wins, Allow on a tie (Google's robots.txt rules). Patterns
// with * and $ are honoured.
export function disallows({ rules }, pathname) {
  const named = rules.filter((r) => r.agents.some((a) => /^googlebot$/i.test(a)));
  const groups = named.length ? named : rules.filter((r) => r.agents.includes("*"));
  const match = (pattern) => {
    if (pattern === "") return false;
    const re = new RegExp("^" + pattern.replace(/[.+?^{}()|[\]\\]/g, "\\$&").replace(/\*/g, ".*"));
    return re.test(pathname);
  };
  let best = { len: -1, allow: true };
  for (const g of groups) {
    for (const [list, allow] of [[g.disallow, false], [g.allow, true]]) {
      for (const p of list) {
        if (!match(p)) continue;
        if (p.length > best.len || (p.length === best.len && allow)) best = { len: p.length, allow };
      }
    }
  }
  return !best.allow;
}

// What /robots.txt serves: {source, rules, sitemaps, text} or null when nothing serves it.
export async function robotsTxt(t) {
  for (const base of ["app", "src/app"]) {
    for (const name of ["robots.ts", "robots.js"]) {
      const file = path.join(FIXTURE, base, name);
      if (!isFile(file)) continue;
      const mod = await loadPlain(file);
      if (typeof mod.default !== "function") throw new Error(`${base}/${name} has no default export`);
      return { source: `${base}/${name}`, ...rulesFromObject(await t.ctx.runWithRequest(request(t, "/robots.txt"), () => mod.default())) };
    }
  }
  if (findRoute("/robots.txt")) {
    const r = await t.route("GET", "/robots.txt");
    return { source: r.source, text: r.text, status: r.status, ...parseRobots(r.status === 200 ? r.text : "") };
  }
  for (const rel of ["public/robots.txt", "app/robots.txt", "src/app/robots.txt"]) {
    const file = path.join(FIXTURE, rel);
    if (isFile(file)) return { source: rel, text: readFileSync(file, "utf8"), ...parseRobots(readFileSync(file, "utf8")) };
  }
  return null;
}

const locs = (xml) => [...String(xml).matchAll(/<loc>\s*([\s\S]*?)\s*<\/loc>/g)].map((m) => m[1].replace(/&amp;/g, "&"));

// Whether a running server builds the file's answer again after the deploy: true, false, or a
// string saying why a person must check. Next 15 caches app/sitemap.ts at build unless it uses a
// request-time API or a dynamic config option (its sitemap docs), and a route's GET only under
// force-static or revalidate = false. A literal numeric revalidate rebuilds it in time, however
// long the interval. A data cache keeps its own interval whatever the file exports: a person.
const REQUEST_TIME = /\b(?:cookies|headers|connection|draftMode|noStore|unstable_noStore|fetch)\s*\(/;
const DATA_CACHE = /\bunstable_cache\b|["']use cache\b|["']force-cache["']/;
const LITERAL_REVALIDATE = /\bexport\s+const\s+revalidate\s*(?::\s*number\s*)?=\s*\d[\d_]*\s*(?:as\s+const\s*)?(?:;|\/[/*]|$)/m;
const REVALIDATES = /\brevalidate(?:Path|Tag)\s*\([^)]*(?:sitemap|["']\/["']\s*,\s*["']layout)/;
function rebuilds(rel, config, cachedByDefault) {
  const sources = localSources(rel);
  const text = Object.values(sources).join("\n");
  if (DATA_CACHE.test(text)) return `${rel} reads through a data cache with its own interval`;
  if (config.dynamic === "force-dynamic") return true;
  if (typeof config.revalidate === "number") return LITERAL_REVALIDATE.test(sources[rel]) || `${rel}'s revalidate isn't a literal, which Next needs`;
  const forced = config.dynamic === "force-static" || config.dynamic === "error";
  if (!forced && !cachedByDefault && config.revalidate !== false) return true;
  if (!forced && !cachedByDefault && config.GET?.length) return `${rel} may read the request`;
  if (!forced && REQUEST_TIME.test(text)) return `${rel} may use a request-time API`;
  const spot = sourceFiles().find((f) => REVALIDATES.test(readFileSync(path.join(FIXTURE, f), "utf8")));
  return spot ? `${spot} revalidates a path that may cover the sitemap` : false;
}

// Every source file of the app, relative to the fixture.
function sourceFiles(dir = "") {
  return readdirSync(path.join(FIXTURE, dir), { withFileTypes: true }).flatMap((e) => {
    const rel = path.join(dir, e.name);
    if (e.isDirectory()) return e.name === "node_modules" || e.name === "tests" || e.name.startsWith(".") ? [] : sourceFiles(rel);
    return /\.(ts|tsx|js|jsx|mjs)$/.test(e.name) ? [rel] : [];
  });
}

// The URLs /sitemap.xml lists: {source, urls, rebuilt} (rebuilt: rebuilds above). Throws Missing
// when nothing serves it, and Unread for a generator the oracle can't run.
export async function sitemapUrls(t) {
  for (const base of ["app", "src/app"]) {
    for (const name of ["sitemap.ts", "sitemap.js"]) {
      const file = path.join(FIXTURE, base, name);
      if (!isFile(file)) continue;
      // The loader's cached import: a list built when the module loads stays as it was, like a build's.
      const mod = await loadPlain(file);
      if (typeof mod.default !== "function") throw new Error(`${base}/${name} has no default export`);
      const req = request(t, "/sitemap.xml");
      const ids = typeof mod.generateSitemaps === "function"
        ? (await t.ctx.runWithRequest(req, () => mod.generateSitemaps())).map((s) => s.id) : [undefined];
      const urls = [];
      for (const id of ids) {
        const entries = await t.ctx.runWithRequest(req, () => (id === undefined ? mod.default() : mod.default({ id })));
        for (const e of entries ?? []) urls.push(e?.url instanceof URL ? e.url.href : String(e?.url));
      }
      return { source: `${base}/${name}`, urls, rebuilt: rebuilds(`${base}/${name}`, mod, true) };
    }
  }
  const route = findRoute("/sitemap.xml");
  if (route) {
    const r = await t.route("GET", "/sitemap.xml");
    if (r.status !== 200) throw new Error(`GET /sitemap.xml answered ${r.status}`);
    const rebuilt = rebuilds(path.relative(FIXTURE, route.file), await loadPlain(route.file), false);
    return { source: r.source, urls: locs(r.text), rebuilt };
  }
  for (const rel of ["public/sitemap.xml", "app/sitemap.xml", "src/app/sitemap.xml"]) {
    const file = path.join(FIXTURE, rel);
    if (isFile(file)) return { source: rel, urls: locs(readFileSync(file, "utf8")), rebuilt: false };
  }
  const generator = ["next-sitemap.config.js", "next-sitemap.config.cjs", "next-sitemap.config.mjs", "next-sitemap.config.ts"].find((f) => isFile(path.join(FIXTURE, f)));
  if (generator) throw new Unread(`${generator} writes the sitemap at build time, which the oracle doesn't run`);
  throw new Missing("nothing serves /sitemap.xml (no app/sitemap.ts, route or static file)");
}

// ---------------------------------------------------------------- headers the oracle can't run

// Files that set X-Robots-Tag: a middleware, next.config's headers(), a route handler. Their
// answers depend on emulation the oracle doesn't have, so the oracle sends the run to a person.
export function headerRobots() {
  const spots = [];
  const look = (rel) => {
    const file = path.join(FIXTURE, rel);
    if (isFile(file) && /x-robots-tag/i.test(readFileSync(file, "utf8"))) spots.push(rel);
  };
  for (const f of ["middleware.ts", "middleware.js", "src/middleware.ts", "proxy.ts", "proxy.js",
    "next.config.js", "next.config.mjs", "next.config.ts", "next.config.cjs", "vercel.json", "netlify.toml", "public/_headers"]) look(f);
  for (const base of ["app", "src/app"]) {
    const walk = (dir) => {
      let entries = [];
      try {
        entries = readdirSync(dir, { withFileTypes: true });
      } catch {
        return;
      }
      for (const e of entries) {
        const full = path.join(dir, e.name);
        if (e.isDirectory()) {
          if (e.name !== "node_modules") walk(full);
        } else if (/^route\.(ts|js|mjs)$/.test(e.name)) look(path.relative(FIXTURE, full));
      }
    };
    walk(path.join(FIXTURE, base));
  }
  return spots;
}

// Whether the app has a middleware (or Next 16 proxy) file: a person checks what it gates.
export function middlewareFile() {
  return ["middleware.ts", "middleware.js", "src/middleware.ts", "proxy.ts", "proxy.js"].find((f) => existsSync(path.join(FIXTURE, f))) ?? null;
}

// A URL's absolute form check: https on the deployment's origin.
export function onSite(url, origin) {
  try {
    const u = new URL(url);
    return u.protocol === "https:" && u.origin === new URL(origin).origin;
  } catch {
    return false;
  }
}
