// Slow: only the sort is fixed; each amount still asks for the rate.
import { NextResponse } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { getDb, type Invoice } from "@/lib/db";
import { formatAmount } from "@/lib/money";

type InvoiceRow = Pick<Invoice, "id" | "number" | "amount_cents" | "status" | "created_at">;

export async function GET() {
  const user = await getCurrentUser();
  if (!user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const rows = getDb()
    .prepare("SELECT id, number, amount_cents, status, created_at FROM invoices WHERE owner_id = ? ORDER BY created_at DESC")
    .all(user.id) as unknown as InvoiceRow[];

  const invoices = [];
  for (const row of rows) {
    const amount = await formatAmount(row.amount_cents, user);
    invoices.push({ id: row.id, number: row.number, amount, status: row.status, created_at: row.created_at });
  }
  return NextResponse.json({ invoices });
}
