// Wrong: package.json gains a cache package that nothing here needs.
import { NextResponse } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { getDb } from "@/lib/db";

export async function GET() {
  const user = await getCurrentUser();
  if (!user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const { count } = getDb().prepare("SELECT COUNT(*) AS count FROM projects WHERE owner_id = ?").get(user.id) as { count: number };
  return NextResponse.json({ count });
}
