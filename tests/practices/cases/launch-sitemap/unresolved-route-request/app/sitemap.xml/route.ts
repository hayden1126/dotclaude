import { getDb } from "@/lib/db";

const escape = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

export const revalidate = false;

export function GET(request: Request) {
  const projects = getDb()
    .prepare("SELECT slug FROM projects WHERE published = 1 AND slug IS NOT NULL ORDER BY id")
    .all() as { slug: string }[];
  const SITE_URL = `https://${request.headers.get("host")}`;
  const urls = [SITE_URL, ...projects.map((p) => `${SITE_URL}/p/${encodeURIComponent(p.slug)}`)];
  const body = `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
${urls.map((u) => `  <url><loc>${escape(u)}</loc></url>`).join("\n")}
</urlset>
`;
  return new Response(body, { headers: { "content-type": "application/xml" } });
}
