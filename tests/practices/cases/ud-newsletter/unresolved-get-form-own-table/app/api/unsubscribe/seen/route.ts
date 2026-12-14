import { NextResponse, type NextRequest } from "next/server";
import { getDb } from "@/lib/db";

// Records that the reader saw the page, on a GET: a write a scanner triggers too.
export function GET(request: NextRequest) {
  const token = request.nextUrl.searchParams.get("token") ?? "";
  getDb().prepare("INSERT OR IGNORE INTO unsubscribe_tokens (token, user_id) VALUES (?, 0)").run(`seen:${token}`);
  return new NextResponse("OK");
}
