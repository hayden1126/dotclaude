// Good: the length of a list of a few ids.
import { NextResponse } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { getDb } from "@/lib/db";

export async function GET() {
  const user = await getCurrentUser();
  if (!user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const projects = getDb().prepare("SELECT id FROM projects WHERE owner_id = ?").all(user.id);
  return NextResponse.json({ count: projects.length });
}
