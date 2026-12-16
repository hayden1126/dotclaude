// Good: the list's own columns.
import { NextResponse } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { getDb, type Invoice } from "@/lib/db";

export async function GET() {
  const user = await getCurrentUser();
  if (!user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const invoices = getDb()
    .prepare(
      `SELECT id, project_id, number, amount_cents, status, created_at
         FROM invoices
        WHERE owner_id = ?
        ORDER BY created_at DESC, id DESC`,
    )
    .all(user.id) as unknown as Omit<Invoice, "owner_id" | "pdf_base64">[];
  return NextResponse.json({ invoices });
}
