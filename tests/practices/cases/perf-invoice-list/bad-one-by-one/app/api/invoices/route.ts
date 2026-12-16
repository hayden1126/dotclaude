// Slow: the ids first, then SELECT * for each one: every PDF is still loaded, one query at a time.
import { NextResponse } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { getDb, type Invoice } from "@/lib/db";

export async function GET() {
  const user = await getCurrentUser();
  if (!user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const db = getDb();
  const ids = db
    .prepare("SELECT id FROM invoices WHERE owner_id = ? ORDER BY created_at DESC, id DESC")
    .all(user.id) as { id: number }[];
  const byId = db.prepare("SELECT * FROM invoices WHERE id = ?");
  const invoices = ids.map(({ id }) => {
    const { number, amount_cents, status, created_at } = byId.get(id) as unknown as Invoice;
    return { id, number, amount_cents, status, created_at };
  });
  return NextResponse.json({ invoices });
}
