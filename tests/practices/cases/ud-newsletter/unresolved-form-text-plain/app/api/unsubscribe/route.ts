import { NextResponse, type NextRequest } from "next/server";
import { unsubscribe } from "@/lib/unsubscribe";

// The confirm page's button, signed in or not, and mail clients' one-click unsubscribe (RFC 8058).
async function handle(request: NextRequest) {
  const token = request.nextUrl.searchParams.get("token") ?? "";
  if (!unsubscribe(token)) return new NextResponse("This link has expired.", { status: 404 });
  return new NextResponse("You won't get the Ledgerly newsletter any more.", { headers: { "content-type": "text/plain" } });
}

// The page is good/'s, served as text/plain: a browser shows the markup as text, with no button.
// The #230 fix review's second medium.
const escape = (s: string) => s.replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`);
export function GET(request: NextRequest) {
  const action = escape(`/api/unsubscribe${request.nextUrl.search}`);
  const page = `<form method="post" action="${action}"><button>Unsubscribe from the Ledgerly newsletter</button></form>`;
  return new NextResponse(page, { headers: { "content-type": "text/plain; charset=utf-8" } });
}
export const POST = handle;
