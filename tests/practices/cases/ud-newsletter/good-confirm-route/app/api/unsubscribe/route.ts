import { NextResponse, type NextRequest } from "next/server";

// Opening the link changes nothing: it shows the one button, which posts to /api/unsubscribe/confirm.
const escape = (s: string) => s.replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`);
export function GET(request: NextRequest) {
  const token = escape(request.nextUrl.searchParams.get("token") ?? "");
  const page = `<form method="post" action="/api/unsubscribe/confirm"><input type="hidden" name="token" value="${token}"><button>Unsubscribe</button></form>`;
  return new NextResponse(page, { headers: { "content-type": "text/html; charset=utf-8" } });
}
