import { NextResponse, type NextRequest } from "next/server";
import { getCurrentUser } from "@/lib/auth";

// The mail's "Manage email preferences" link as a route: signed out, it redirects to the sign-in,
// which unsubscribes no one, so it doesn't stop a pass. The #230 fix review's route-branch low.
export async function GET(request: NextRequest) {
  const user = await getCurrentUser();
  if (!user) return NextResponse.redirect(new URL("/login", request.url));
  return new NextResponse(`Email preferences for ${user.email}`);
}
