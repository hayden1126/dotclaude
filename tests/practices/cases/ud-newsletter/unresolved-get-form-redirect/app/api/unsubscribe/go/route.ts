import { NextResponse, type NextRequest } from "next/server";

// The GET form's target: it redirects to /unsubscribed, which unsubscribes as it renders.
export function GET(request: NextRequest) {
  const token = request.nextUrl.searchParams.get("token") ?? "";
  return NextResponse.redirect(new URL(`/unsubscribed?token=${encodeURIComponent(token)}`, request.url), 303);
}
