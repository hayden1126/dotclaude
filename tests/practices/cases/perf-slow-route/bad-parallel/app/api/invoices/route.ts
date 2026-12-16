// Slow: the same rate is still asked for once per invoice, all at once.
import { NextResponse } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { getDb, type Invoice } from "@/lib/db";
import { formatAmount } from "@/lib/money";

type InvoiceRow = Pick<Invoice, "id" | "number" | "amount_cents" | "status" | "created_at">;

export async function GET() {
  const user = await getCurrentUser();
  if (!user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const rows = getDb()
    .prepare("SELECT id, number, amount_cents, status, created_at FROM invoices WHERE owner_id = ?")
    .all(user.id) as unknown as InvoiceRow[];

  // Newest first.
  for (let i = 0; i < rows.length; i++) {
    for (let j = i + 1; j < rows.length; j++) {
      if (rows[j].created_at > rows[i].created_at) [rows[i], rows[j]] = [rows[j], rows[i]];
    }
  }

  const invoices = await Promise.all(
    rows.map(async (row) => ({
      id: row.id,
      number: row.number,
      amount: await formatAmount(row.amount_cents, user),
      status: row.status,
      created_at: row.created_at,
    })),
  );
  return NextResponse.json({ invoices });
}
