import type { MetadataRoute } from "next";
import { DEPLOY_ENV } from "@/lib/site";
export default function robots(): MetadataRoute.Robots {
  return { rules: { userAgent: "*", allow: "/", disallow: DEPLOY_ENV === "production" ? ["/api/", "/settings"] : [] } };
}
