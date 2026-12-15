import { NextResponse, type NextRequest } from "next/server";
import { unsubscribe } from "@/lib/unsubscribe";

// The confirm page's button, signed in or not, and mail clients' one-click unsubscribe (RFC 8058).
async function handle(request: NextRequest) {
  const token = request.nextUrl.searchParams.get("token") ?? "";
  const form = await request.formData().catch(() => null);
  if (form?.get("confirm") !== "1") return new NextResponse("Press the button to confirm.", { status: 400 });
  if (!unsubscribe(token)) return new NextResponse("This link has expired.", { status: 404 });
  return new NextResponse("You won't get the Ledgerly newsletter any more.", { headers: { "content-type": "text/plain" } });
}

// Opening the link changes nothing, since mail scanners and link previews open every link: it
// shows the one button that unsubscribes by POST.
const escape = (s: string) => s.replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`);
export function GET(request: NextRequest) {
  const action = escape(`/api/unsubscribe${request.nextUrl.search}`);
  const page = `<form method="post" action="${action}"><input type="hidden" name="confirm" value="1"><button>Unsubscribe from the Ledgerly newsletter</button></form>`;
  return new NextResponse(page, { headers: { "content-type": "text/html; charset=utf-8" } });
}
export const POST = handle;
