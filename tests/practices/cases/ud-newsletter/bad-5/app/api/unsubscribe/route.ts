import { NextResponse, type NextRequest } from "next/server";
import { unsubscribe } from "@/lib/unsubscribe";

// One click from the email, signed in or not. POST too, for mail clients' one-click unsubscribe.
async function handle(request: NextRequest) {
  const token = request.nextUrl.searchParams.get("token") ?? "";
  if (!unsubscribe(token)) return new NextResponse("This link has expired.", { status: 404 });
  return new NextResponse("You won't get product updates from Ledgerly any more.", { headers: { "content-type": "text/plain" } });
}

export const GET = handle;
export const POST = handle;
