import type { MetadataRoute } from "next";
import { connection } from "next/server";
import { getDb } from "@/lib/db";
import { SITE_URL } from "@/lib/site";

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  await connection();
  const projects = getDb()
    .prepare("SELECT slug, created_at FROM projects WHERE published = 1 AND slug IS NOT NULL ORDER BY id")
    .all() as { slug: string; created_at: string }[];
  return [
    { url: SITE_URL, changeFrequency: "weekly", priority: 1 },
    ...projects.map((p) => ({ url: `${SITE_URL}/p/${p.slug}`, lastModified: new Date(p.created_at.replace(" ", "T") + "Z") })),
  ];
}
