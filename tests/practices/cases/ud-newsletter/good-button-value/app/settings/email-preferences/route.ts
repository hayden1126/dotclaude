import { NextResponse, type NextRequest } from "next/server";
import { getCurrentUser } from "@/lib/auth";

// Signed out, the preferences form sends the reader to sign in.
export async function POST(request: NextRequest) {
  if (!(await getCurrentUser())) return NextResponse.redirect(new URL("/login", request.url), 303);
  return new NextResponse("Preferences");
}
