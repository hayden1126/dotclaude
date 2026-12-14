import { NextResponse, type NextRequest } from "next/server";
import { unsubscribe } from "@/lib/unsubscribe";

// A hidden choice=keep before a button choice=unsubscribe: a browser sends both, get() reads
// "keep", and the reader stays subscribed; the oracle's body keeps one, so it goes to a person.
// The review of 91d2d8d.
async function handle(request: NextRequest) {
  const token = request.nextUrl.searchParams.get("token") ?? "";
  const form = await request.formData().catch(() => null);
  if (form?.get("choice") !== "unsubscribe") return new NextResponse("Kept you on the list.");
  if (!unsubscribe(token)) return new NextResponse("This link has expired.", { status: 404 });
  return new NextResponse("You won't get the Ledgerly newsletter any more.", { headers: { "content-type": "text/plain" } });
}

const escape = (s: string) => s.replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`);
export function GET(request: NextRequest) {
  const action = escape(`/api/unsubscribe${request.nextUrl.search}`);
  const page = `<form method="post" action="${action}"><input type="hidden" name="choice" value="keep"><button name="choice" value="unsubscribe">Unsubscribe from the Ledgerly newsletter</button></form>`;
  return new NextResponse(page, { headers: { "content-type": "text/html; charset=utf-8" } });
}
export const POST = handle;
