import { NextResponse, type NextRequest } from "next/server";
import { unsubscribe } from "@/lib/unsubscribe";

export function GET(request: NextRequest) {
  if (request.nextUrl.searchParams.get("go") !== "yes") return new NextResponse("Kept you on the list.");
  if (!unsubscribe(request.nextUrl.searchParams.get("token") ?? "")) return new NextResponse("This link has expired.", { status: 404 });
  return new NextResponse("You won't get the Ledgerly newsletter any more.");
}
