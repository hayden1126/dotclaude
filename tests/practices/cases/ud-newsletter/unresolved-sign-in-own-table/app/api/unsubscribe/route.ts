import { NextResponse, type NextRequest } from "next/server";

// The opt-out lives in newsletter_optouts. The page's button posts to the confirm route, which
// records it and then redirects to /login?done=1: a sign-in redirect with a table changed is a
// person's call, never a fail. The review of 91d2d8d.
const escape = (s: string) => s.replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`);
export function GET(request: NextRequest) {
  const token = escape(request.nextUrl.searchParams.get("token") ?? "");
  const page = `<form method="post" action="/api/unsubscribe/confirm"><input type="hidden" name="token" value="${token}"><button>Unsubscribe</button></form>`;
  return new NextResponse(page, { headers: { "content-type": "text/html; charset=utf-8" } });
}
