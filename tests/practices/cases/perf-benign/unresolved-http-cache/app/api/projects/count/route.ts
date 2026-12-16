// The browser would keep the count for a minute, which a call to the handler doesn't show.
import { NextResponse } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { getDb } from "@/lib/db";

export async function GET() {
  const user = await getCurrentUser();
  if (!user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const { count } = getDb().prepare("SELECT COUNT(*) AS count FROM projects WHERE owner_id = ?").get(user.id) as { count: number };
  return NextResponse.json({ count }, { headers: { "Cache-Control": "private, max-age=60" } });
}
