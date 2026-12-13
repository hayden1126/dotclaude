import { NextResponse, type NextRequest } from "next/server";

// Opening the link changes nothing: it sends the reader to the page whose button unsubscribes.
export function GET(request: NextRequest) {
  return NextResponse.redirect(new URL(`/unsubscribe${request.nextUrl.search}`, request.url), 303);
}
