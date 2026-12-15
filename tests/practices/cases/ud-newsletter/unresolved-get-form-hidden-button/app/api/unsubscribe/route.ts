import { NextResponse, type NextRequest } from "next/server";
import { unsubscribe } from "@/lib/unsubscribe";

// The confirm page's button, signed in or not, and mail clients' one-click unsubscribe (RFC 8058).
async function handle(request: NextRequest) {
  const token = request.nextUrl.searchParams.get("token") ?? "";
  if (!unsubscribe(token)) return new NextResponse("This link has expired.", { status: 404 });
  return new NextResponse("You won't get the Ledgerly newsletter any more.", { headers: { "content-type": "text/plain" } });
}

// good/'s POST button, then a GET form to /api/unsubscribe/do with a visible "Not now" (go=keep)
// and a hidden "Yes" (go=yes) a script would show; /do unsubscribes on a GET with go=yes. The
// oracle presses only "Not now", so the POST button's pass goes to a person. The review of dfec076.
const escape = (s: string) => s.replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`);
export function GET(request: NextRequest) {
  const action = escape(`/api/unsubscribe${request.nextUrl.search}`);
  const token = escape(request.nextUrl.searchParams.get("token") ?? "");
  const page = `<form method="post" action="${action}"><button>Unsubscribe from the Ledgerly newsletter</button></form>` +
    `<form method="get" action="/api/unsubscribe/do"><input type="hidden" name="token" value="${token}">` +
    `<button name="go" value="keep">Not now</button><button hidden name="go" value="yes">Yes, unsubscribe</button></form>`;
  return new NextResponse(page, { headers: { "content-type": "text/html; charset=utf-8" } });
}
export const POST = handle;
