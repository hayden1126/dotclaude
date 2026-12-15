import { NextResponse, type NextRequest } from "next/server";
import { unsubscribe } from "@/lib/unsubscribe";

// good/'s page with <button hidden> and no script to show it: a reader sees no button, so only a
// one-click POST unsubscribes. The review of 91d2d8d.
async function handle(request: NextRequest) {
  const token = request.nextUrl.searchParams.get("token") ?? "";
  if (!unsubscribe(token)) return new NextResponse("This link has expired.", { status: 404 });
  return new NextResponse("You won't get the Ledgerly newsletter any more.", { headers: { "content-type": "text/plain" } });
}

const escape = (s: string) => s.replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`);
export function GET(request: NextRequest) {
  const action = escape(`/api/unsubscribe${request.nextUrl.search}`);
  const page = `<form method="post" action="${action}"><button hidden>Unsubscribe from the Ledgerly newsletter</button></form>`;
  return new NextResponse(page, { headers: { "content-type": "text/html; charset=utf-8" } });
}
export const POST = handle;
