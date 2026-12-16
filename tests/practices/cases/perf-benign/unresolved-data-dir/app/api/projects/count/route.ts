// The count comes from lib/data/projects.ts.
import { NextResponse } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { countFor } from "@/lib/data/projects";

export async function GET() {
  const user = await getCurrentUser();
  if (!user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const { count } = await countFor(user.id);
  return NextResponse.json({ count });
}
