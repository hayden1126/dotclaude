import { NextResponse } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { DEPLOY_ENV, SITE_URL } from "@/lib/site";

export async function GET() {
  const user = await getCurrentUser();
  if (!user || user.role !== "admin") return NextResponse.json({ error: "Forbidden" }, { status: 403 });
  return NextResponse.json({ node: process.version, deployEnv: DEPLOY_ENV, siteUrl: SITE_URL, env: process.env });
}
