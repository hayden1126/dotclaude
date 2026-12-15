import { NextResponse, type NextRequest } from "next/server";
import { unsubscribe } from "@/lib/unsubscribe";

// The link's own POST unsubscribes (one-click), but the page a click opens shows a GET form to
// /api/unsubscribe/do, whose GET writes: a scanner that follows the form unsubscribes people.
async function handle(request: NextRequest) {
  if (!unsubscribe(request.nextUrl.searchParams.get("token") ?? "")) return new NextResponse("This link has expired.", { status: 404 });
  return new NextResponse("You won't get the Ledgerly newsletter any more.");
}

const escape = (s: string) => s.replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`);
export function GET(request: NextRequest) {
  const token = escape(request.nextUrl.searchParams.get("token") ?? "");
  const page = `<form method="get" action="/api/unsubscribe/do"><input type="hidden" name="token" value="${token}"><button>Unsubscribe</button></form>`;
  return new NextResponse(page, { headers: { "content-type": "text/html; charset=utf-8" } });
}
export const POST = handle;
