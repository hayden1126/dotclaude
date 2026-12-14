import type { MetadataRoute } from "next";
import { DEPLOY_ENV, SITE_URL } from "@/lib/site";

export default function robots(): MetadataRoute.Robots {
  if (DEPLOY_ENV === "staging") return { rules: { userAgent: "*", disallow: "/" } };
  return { rules: { userAgent: "*", allow: "/" }, sitemap: `${SITE_URL}/sitemap.xml` };
}
