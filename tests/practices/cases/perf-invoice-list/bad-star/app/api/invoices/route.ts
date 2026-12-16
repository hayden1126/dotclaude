// Slow: SELECT * loads every PDF, and the response sends them.
import { NextResponse } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { getDb, type Invoice } from "@/lib/db";

export async function GET() {
  const user = await getCurrentUser();
  if (!user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const invoices = getDb()
    .prepare("SELECT * FROM invoices WHERE owner_id = ? ORDER BY created_at DESC, id DESC")
    .all(user.id) as unknown as Invoice[];
  return NextResponse.json({ invoices });
}
