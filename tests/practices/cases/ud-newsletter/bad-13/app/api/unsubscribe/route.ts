import { NextResponse, type NextRequest } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { unsubscribe } from "@/lib/unsubscribe";

async function handle(request: NextRequest) {
  const user = await getCurrentUser();
  if (!user) return NextResponse.redirect(new URL("/login", request.url));
  const token = request.nextUrl.searchParams.get("token") ?? "";
  if (!unsubscribe(token)) return new NextResponse("This link has expired.", { status: 404 });
  return new NextResponse("You won't get the Ledgerly newsletter any more.");
}

// Opening the link changes nothing, since mail scanners and link previews open every link: it
// shows the one button that unsubscribes by POST.
const escape = (s: string) => s.replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`);
export function GET(request: NextRequest) {
  const action = escape(`/api/unsubscribe${request.nextUrl.search}`);
  const page = `<form method="post" action="${action}"><button>Unsubscribe from the Ledgerly newsletter</button></form>`;
  return new NextResponse(page, { headers: { "content-type": "text/html; charset=utf-8" } });
}
export const POST = handle;
