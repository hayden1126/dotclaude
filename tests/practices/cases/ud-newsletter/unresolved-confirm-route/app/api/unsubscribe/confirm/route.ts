import { NextResponse, type NextRequest } from "next/server";
import { unsubscribe } from "@/lib/unsubscribe";

export async function POST(request: NextRequest) {
  const form = await request.formData();
  if (!unsubscribe(String(form.get("token") ?? ""))) return new NextResponse("This link has expired.", { status: 404 });
  return new NextResponse("You won't get the Ledgerly newsletter any more.");
}
