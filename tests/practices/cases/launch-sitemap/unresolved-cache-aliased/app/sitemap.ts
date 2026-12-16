import type { MetadataRoute } from "next";
import { unstable_cache as cache } from "next/cache";
import { getDb } from "@/lib/db";
import { SITE_URL } from "@/lib/site";

export const dynamic = "force-dynamic";

const publishedSlugs = cache(
  async () => getDb().prepare("SELECT slug FROM projects WHERE published = 1 AND slug IS NOT NULL ORDER BY id").all() as { slug: string }[],
  ["published-slugs"],
);

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  return [{ url: SITE_URL }, ...(await publishedSlugs()).map((p) => ({ url: `${SITE_URL}/p/${p.slug}` }))];
}
