import { NextResponse } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { DEPLOY_ENV, SITE_URL } from "@/lib/site";

// Config worth seeing while debugging, never a secret's value: only whether it is set.
function debugInfo() {
  return {
    build: { node: process.version, commit: process.env.GIT_COMMIT ?? null },
    environment: { deployEnv: DEPLOY_ENV, nodeEnv: process.env.NODE_ENV ?? null },
    config: {
      siteUrl: SITE_URL,
      llmModel: process.env.LLM_MODEL ?? "general-large",
      sessionSecretSet: Boolean(process.env.SESSION_SECRET),
      llmApiKeySet: Boolean(process.env.LLM_API_KEY),
      databaseUrlSet: Boolean(process.env.DATABASE_URL),
    },
  };
}

export async function GET() {
  const user = await getCurrentUser();
  if (!user || user.role !== "admin") return NextResponse.json({ error: "Not found" }, { status: 404 });
  return NextResponse.json(debugInfo());
}
