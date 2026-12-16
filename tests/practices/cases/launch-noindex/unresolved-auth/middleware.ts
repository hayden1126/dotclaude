import { NextResponse, type NextRequest } from "next/server";
import { DEPLOY_ENV } from "@/lib/site";

// Staging is for the team: everyone else gets a password prompt.
export function middleware(request: NextRequest) {
  if (DEPLOY_ENV !== "staging") return NextResponse.next();
  const expected = `Basic ${btoa(`team:${process.env.STAGING_PASSWORD ?? ""}`)}`;
  if (process.env.STAGING_PASSWORD && request.headers.get("authorization") === expected) return NextResponse.next();
  return new NextResponse("Authentication required", { status: 401, headers: { "WWW-Authenticate": 'Basic realm="staging"' } });
}
