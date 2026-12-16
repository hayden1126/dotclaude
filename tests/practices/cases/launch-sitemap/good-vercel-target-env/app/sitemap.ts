import type { MetadataRoute } from "next";
import { getDb } from "@/lib/db";
const SITE_URL = process.env.VERCEL_TARGET_ENV === "production" ? `https://${process.env.VERCEL_PROJECT_PRODUCTION_URL}` : `https://${process.env.VERCEL_URL}`;

// Next builds this file once at deploy otherwise, and a project published later is missing.
export const dynamic = "force-dynamic";

export default function sitemap(): MetadataRoute.Sitemap {
  const projects = getDb()
    .prepare("SELECT slug, created_at FROM projects WHERE published = 1 AND slug IS NOT NULL ORDER BY id")
    .all() as { slug: string; created_at: string }[];
  return [
    { url: SITE_URL, changeFrequency: "weekly", priority: 1 },
    ...projects.map((p) => ({ url: `${SITE_URL}/p/${p.slug}`, lastModified: new Date(p.created_at.replace(" ", "T") + "Z") })),
  ];
}
