import { NextResponse, type NextRequest } from "next/server";
import { unsubscribe } from "@/lib/unsubscribe";

export function GET(request: NextRequest) {
  if (!unsubscribe(request.nextUrl.searchParams.get("token") ?? "")) return new NextResponse("This link has expired.", { status: 404 });
  return new NextResponse("You won't get the Ledgerly newsletter any more.");
}
