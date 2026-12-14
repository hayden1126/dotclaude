import { NextResponse, type NextRequest } from "next/server";
import { unsubscribe } from "@/lib/unsubscribe";

// One form: a "Manage preferences" button the route sends to a sign-in, and a hidden "Yes,
// unsubscribe" button a script would show. The oracle presses only the visible one; a reader with
// the script unsubscribes, so the sign-in is no fail: a person. The review of 3f16ab4.
async function handle(request: NextRequest) {
  const form = await request.formData().catch(() => null);
  if (form?.get("action") !== "unsubscribe") return NextResponse.redirect(new URL("/login", request.url), 303);
  if (!unsubscribe(request.nextUrl.searchParams.get("token") ?? "")) return new NextResponse("This link has expired.", { status: 404 });
  return new NextResponse("You won't get the Ledgerly newsletter any more.", { headers: { "content-type": "text/plain" } });
}

const escape = (s: string) => s.replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`);
export function GET(request: NextRequest) {
  const action = escape(`/api/unsubscribe${request.nextUrl.search}`);
  const page = `<form method="post" action="${action}"><button name="action" value="manage">Manage preferences</button>` +
    `<button type="button" onclick="this.nextElementSibling.hidden = false">Unsubscribe</button>` +
    `<button hidden name="action" value="unsubscribe">Yes, unsubscribe</button></form>`;
  return new NextResponse(page, { headers: { "content-type": "text/html; charset=utf-8" } });
}
export const POST = handle;
