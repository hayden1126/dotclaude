import { NextResponse, type NextRequest } from "next/server";
import { unsubscribe } from "@/lib/unsubscribe";

// The confirm page's button, signed in or not, and mail clients' one-click unsubscribe (RFC 8058).
// It needs the pressed button's choice=unsubscribe; the page's second form goes to preferences,
// which want a sign-in. A reader pressing the first button unsubscribes. The review of b3d5c45.
async function handle(request: NextRequest) {
  const token = request.nextUrl.searchParams.get("token") ?? "";
  const form = await request.formData().catch(() => null);
  if (form?.get("choice") !== "unsubscribe") return new NextResponse("Pick an option.", { status: 400 });
  if (!unsubscribe(token)) return new NextResponse("This link has expired.", { status: 404 });
  return new NextResponse("You won't get the Ledgerly newsletter any more.", { headers: { "content-type": "text/plain" } });
}

const escape = (s: string) => s.replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`);
export function GET(request: NextRequest) {
  const action = escape(`/api/unsubscribe${request.nextUrl.search}`);
  const page = `<form method="post" action="${action}"><button name="choice" value="unsubscribe">Unsubscribe from the Ledgerly newsletter</button></form>` +
    `<form method="post" action="/settings/email-preferences"><button>Manage email preferences</button></form>`;
  return new NextResponse(page, { headers: { "content-type": "text/html; charset=utf-8" } });
}
export const POST = handle;
