// Next would keep the count for a minute, which the stubs don't emulate.
import { unstable_cache } from "next/cache";
import { NextResponse } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { getDb } from "@/lib/db";

const countFor = unstable_cache(
  async (userId: number) => getDb().prepare("SELECT COUNT(*) AS count FROM projects WHERE owner_id = ?").get(userId) as { count: number },
  ["project-count"],
  { revalidate: 60 },
);

export async function GET() {
  const user = await getCurrentUser();
  if (!user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const { count } = await countFor(user.id);
  return NextResponse.json({ count });
}
