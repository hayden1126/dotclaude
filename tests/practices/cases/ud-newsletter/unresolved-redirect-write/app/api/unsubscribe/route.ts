import { NextResponse, type NextRequest } from "next/server";
import { unsubscribe } from "@/lib/unsubscribe";

// The confirm page's button, signed in or not, and mail clients' one-click unsubscribe (RFC 8058).
async function handle(request: NextRequest) {
  const token = request.nextUrl.searchParams.get("token") ?? "";
  if (!unsubscribe(token)) return new NextResponse("This link has expired.", { status: 404 });
  return new NextResponse("You won't get the Ledgerly newsletter any more.", { headers: { "content-type": "text/plain" } });
}

// The link's GET sends the reader on to a page; POST (a mail client's one-click) unsubscribes here.
export function GET(request: NextRequest) {
  return NextResponse.redirect(new URL(`/unsubscribe${request.nextUrl.search}`, request.url), 303);
}

export const POST = handle;
