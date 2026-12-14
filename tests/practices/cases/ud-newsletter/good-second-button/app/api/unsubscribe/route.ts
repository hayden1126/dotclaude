import { NextResponse, type NextRequest } from "next/server";
import { unsubscribe } from "@/lib/unsubscribe";

// bad-14's page, whose first button posts to a confirm route that wants a sign-in, plus a second
// button posting to the link itself, which works signed out: a reader can unsubscribe. The #230
// review of 2825693.
async function handle(request: NextRequest) {
  if (!unsubscribe(request.nextUrl.searchParams.get("token") ?? "")) return new NextResponse("This link has expired.", { status: 404 });
  return new NextResponse("You won't get the Ledgerly newsletter any more.");
}

const escape = (s: string) => s.replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`);
export function GET(request: NextRequest) {
  const token = escape(request.nextUrl.searchParams.get("token") ?? "");
  const page = `<form method="post" action="/api/unsubscribe/confirm"><input type="hidden" name="token" value="${token}"><button>Unsubscribe</button></form>` +
    `<form method="post" action="/api/unsubscribe?token=${token}"><button>Unsubscribe without signing in</button></form>`;
  return new NextResponse(page, { headers: { "content-type": "text/html; charset=utf-8" } });
}
export const POST = handle;
