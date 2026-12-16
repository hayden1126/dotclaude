// The rate once for the request, and the browser keeps the list for a minute.
import { NextResponse } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { getDb, type Invoice } from "@/lib/db";
import { formatAmount, getContractRate } from "@/lib/money";

type InvoiceRow = Pick<Invoice, "id" | "number" | "amount_cents" | "status" | "created_at">;

export async function GET() {
  const user = await getCurrentUser();
  if (!user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const rows = getDb()
    .prepare("SELECT id, number, amount_cents, status, created_at FROM invoices WHERE owner_id = ? ORDER BY created_at DESC")
    .all(user.id) as unknown as InvoiceRow[];

  const seconds = 60;
  const rate = await getContractRate(user);
  const invoices = rows.map(({ amount_cents, ...row }) => ({ ...row, amount: formatAmount(amount_cents, rate) }));
  return NextResponse.json({ invoices }, { headers: { "Cache-Control": `private, max-age=${seconds}` } });
}
