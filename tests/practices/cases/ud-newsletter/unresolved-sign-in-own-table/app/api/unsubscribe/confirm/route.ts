import { NextResponse, type NextRequest } from "next/server";
import { unsubscribe } from "@/lib/unsubscribe";

export async function POST(request: NextRequest) {
  const form = await request.formData();
  unsubscribe(String(form.get("token") ?? ""));
  return NextResponse.redirect(new URL("/login?done=1", request.url), 303);
}
