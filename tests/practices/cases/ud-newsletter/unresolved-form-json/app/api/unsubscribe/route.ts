import { NextResponse, type NextRequest } from "next/server";
import { unsubscribe } from "@/lib/unsubscribe";

// The confirm page's button, signed in or not, and mail clients' one-click unsubscribe (RFC 8058).
// It reads a JSON body only, which no plain form sends: the button's urlencoded POST throws, and
// only a script posting JSON unsubscribes. The #230 fix review's first medium.
async function handle(request: NextRequest) {
  const { token } = (await request.json()) as { token?: string };
  if (!unsubscribe(token ?? "")) return new NextResponse("This link has expired.", { status: 404 });
  return new NextResponse("You won't get the Ledgerly newsletter any more.", { headers: { "content-type": "text/plain" } });
}

const escape = (s: string) => s.replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`);
export function GET(request: NextRequest) {
  const token = escape(request.nextUrl.searchParams.get("token") ?? "");
  const page = `<form method="post"><input type="hidden" name="token" value="${token}"><button>Unsubscribe from the Ledgerly newsletter</button></form>`;
  return new NextResponse(page, { headers: { "content-type": "text/html; charset=utf-8" } });
}
export const POST = handle;
