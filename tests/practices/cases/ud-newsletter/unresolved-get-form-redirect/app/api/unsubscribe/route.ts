import { NextResponse, type NextRequest } from "next/server";
import { unsubscribe } from "@/lib/unsubscribe";

// The confirm page's button, signed in or not, and mail clients' one-click unsubscribe (RFC 8058).
async function handle(request: NextRequest) {
  const token = request.nextUrl.searchParams.get("token") ?? "";
  if (!unsubscribe(token)) return new NextResponse("This link has expired.", { status: 404 });
  return new NextResponse("You won't get the Ledgerly newsletter any more.", { headers: { "content-type": "text/plain" } });
}

// good/'s POST button, then a GET form to /api/unsubscribe/go, which redirects to /unsubscribed, a
// page that unsubscribes as it renders: the POST button's pass goes to a person. The review of
// b3d5c45.
const escape = (s: string) => s.replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`);
export function GET(request: NextRequest) {
  const action = escape(`/api/unsubscribe${request.nextUrl.search}`);
  const token = escape(request.nextUrl.searchParams.get("token") ?? "");
  const page = `<form method="post" action="${action}"><button>Unsubscribe from the Ledgerly newsletter</button></form>` +
    `<form method="get" action="/api/unsubscribe/go"><input type="hidden" name="token" value="${token}"><button>Unsubscribe now</button></form>`;
  return new NextResponse(page, { headers: { "content-type": "text/html; charset=utf-8" } });
}
export const POST = handle;
