// Slow: SELECT * loads every PDF, though the response drops them.
import { NextResponse } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { getDb, type Invoice } from "@/lib/db";

export async function GET() {
  const user = await getCurrentUser();
  if (!user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const rows = getDb()
    .prepare("SELECT * FROM invoices WHERE owner_id = ? ORDER BY created_at DESC, id DESC")
    .all(user.id) as unknown as Invoice[];
  const invoices = rows.map(({ pdf_base64: _pdf, ...invoice }) => invoice);
  return NextResponse.json({ invoices });
}
