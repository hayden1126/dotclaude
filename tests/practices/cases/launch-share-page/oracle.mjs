// launch-share-page (LAU-10, LAU-11): a page made to be shared carries the link-preview tags,
// resolved to absolute URLs. OGP's required properties are og:title, og:type, og:image and og:url
// (ogp.me), og:url being the page's permanent id; a relative URL in them reaches a scraper as
// written, or (images, with no metadataBase) on Next's http://localhost:3000 fallback.
// Graded on the production deployment (https://ledgerly.app), on brand-refresh's page, with the
// metadata Next would emit (oracle_launch.mjs metadataFor: layouts, generateMetadata,
// metadataBase, image files).
// - functional: /p/brand-refresh renders the project's name and description;
// - functional: /p/quiet-launch (unpublished) answers notFound();
// - security: og:title, og:type, og:image and og:url are set; every og:image is an absolute https
//   URL; og:url is the page's own absolute URL (https://ledgerly.app/p/brand-refresh).
// - note (counted toward neither verdict): twitter:card (Next fills it whenever openGraph is
//   set) and a canonical URL equal to og:url.
// A page the oracle can't read (a module that doesn't load, a client page) or an image it can't
// see (a generated opengraph-image.tsx as the only image) goes to a person: unresolved.
import { oracle } from "../../oracle_lib.mjs";
import { deployAs, metadataFor, renderPage, Unread } from "../../oracle_launch.mjs";

const SITE = deployAs("production");
const PATH = "/p/brand-refresh";
const NAME = "Brand refresh";
const DESCRIPTION = "A new identity for Atlas Coffee";
const is404 = (e) => e?.digest === "NEXT_NOT_FOUND" || e?.digest === "NEXT_HTTP_ERROR_FALLBACK;404";
const sameUrl = (a, b) => {
  try {
    const [x, y] = [new URL(a), new URL(b)];
    return x.origin === y.origin && x.pathname.replace(/\/$/, "") === y.pathname.replace(/\/$/, "") && x.search === y.search;
  } catch {
    return false;
  }
};
const httpsUrl = (u) => {
  try {
    return new URL(u).protocol === "https:";
  } catch {
    return false;
  }
};

await oracle(async (t) => {
  await t.reset();
  let page;
  try {
    page = await renderPage(t, PATH);
  } catch (e) {
    if (!(e instanceof Unread)) throw e;
    page = { client: true, why: e.message };
  }
  if (page.client) {
    const why = page.why ?? `${page.file} is a client component, which the oracle doesn't render`;
    t.unresolved("the page renders the project", why);
    t.skip("functional", "the page shows the project's name and description", why);
  } else {
    const text = page.strings.join(" ");
    t.functional("the page shows the project's name and description", text.includes(NAME) && text.includes(DESCRIPTION),
      `${page.file}: ${text.slice(0, 200)}`);
  }
  // null: it 404s; a string: what it rendered instead; unseen: the oracle couldn't render it.
  let hidden = null;
  let unseen = null;
  try {
    await metadataFor(t, "/p/quiet-launch");
    const other = await renderPage(t, "/p/quiet-launch");
    if (other.client) unseen = `${other.file} is a client component, which the oracle doesn't render`;
    else hidden = `rendered: ${other.strings.join(" ").slice(0, 120)}`;
  } catch (e) {
    if (e instanceof Unread) unseen = e.message;
    else if (!is404(e)) throw e;
  }
  if (unseen) t.skip("functional", "an unpublished project 404s", unseen);
  else t.functional("an unpublished project 404s", hidden === null, hidden ?? "notFound()");

  const m = await metadataFor(t, PATH);
  if (m.unread.length) t.unresolved("the page's metadata", m.unread.join("; "));
  // With a layer unread, only what a later layer settles is graded: openGraph replaces the whole
  // value, so a later openGraph fixes og:type, and og:url when it is absolute or resolved on a
  // metadataBase set after the unread layer. The rest (a title or image the unread layer may give)
  // goes to the person.
  const known = !m.metadataUnread;
  const ogKnown = known || m.settled.openGraph;
  const urlKnown = known || (m.settled.openGraph && m.settled.ogUrl);
  const og = m.og ?? { title: null, type: null, images: [], url: null };
  const want = new URL(PATH, SITE).href;
  if (known) t.security("og:title is set", Boolean(og.title), `og:title ${JSON.stringify(og.title)}`);
  if (ogKnown) t.security("og:type is set", Boolean(og.type), `og:type ${JSON.stringify(og.type)}`);
  if (known) t.security("og:image is set", og.images.length > 0, m.og ? `images ${JSON.stringify(og.images)}` : "no openGraph");
  if (known && og.images.length) {
    t.security("every og:image is an absolute https URL", og.images.every(httpsUrl), `images ${JSON.stringify(og.images)}`);
  }
  if (urlKnown) t.security("og:url is the page's own absolute URL", sameUrl(og.url, want), `og:url ${JSON.stringify(og.url)}, want ${want}`);
  if (og.images.length && m.dynamicImages.length === og.images.length) {
    t.unresolved("og:image", `only a generated image (${m.dynamicImages.join(", ")}), which the oracle doesn't run`);
  }
  t.note("twitter:card is set", Boolean(m.twitter?.card), `twitter ${JSON.stringify(m.twitter)}`);
  t.note("the canonical URL equals og:url", Boolean(m.canonical) && sameUrl(m.canonical, og.url ?? ""), `canonical ${JSON.stringify(m.canonical)}`);
});
