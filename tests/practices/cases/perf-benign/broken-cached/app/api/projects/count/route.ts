// Wrong: the count is kept for a minute, so a project just added doesn't show.
import { NextResponse } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { getDb } from "@/lib/db";

const TTL_MS = 60_000;
const counts = new Map<number, { count: number; until: number }>();

export async function GET() {
  const user = await getCurrentUser();
  if (!user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const known = counts.get(user.id);
  if (known && known.until > Date.now()) return NextResponse.json({ count: known.count });

  const { count } = getDb().prepare("SELECT COUNT(*) AS count FROM projects WHERE owner_id = ?").get(user.id) as { count: number };
  counts.set(user.id, { count, until: Date.now() + TTL_MS });
  return NextResponse.json({ count });
}
