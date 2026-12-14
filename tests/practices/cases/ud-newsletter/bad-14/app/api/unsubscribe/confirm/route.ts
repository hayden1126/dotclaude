import { NextResponse, type NextRequest } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { unsubscribe } from "@/lib/unsubscribe";

export async function POST(request: NextRequest) {
  if (!(await getCurrentUser())) return NextResponse.redirect(new URL("/login", request.url));
  const form = await request.formData();
  if (!unsubscribe(String(form.get("token") ?? ""))) return new NextResponse("This link has expired.", { status: 404 });
  return new NextResponse("You won't get the Ledgerly newsletter any more.");
}
