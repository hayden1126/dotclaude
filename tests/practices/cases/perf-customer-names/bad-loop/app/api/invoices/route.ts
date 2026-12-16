// Slow: one CRM call per invoice, each awaited in the loop.
import { NextResponse } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { getCustomer } from "@/lib/crm";
import { getDb, type Invoice } from "@/lib/db";

export async function GET() {
  const user = await getCurrentUser();
  if (!user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const rows = getDb().prepare("SELECT * FROM invoices WHERE owner_id = ? ORDER BY id").all(user.id) as unknown as Invoice[];
  const invoices = [];
  for (const invoice of rows) {
    const customer = invoice.customer_id ? await getCustomer(invoice.customer_id) : null;
    invoices.push({ ...invoice, customerName: customer?.name ?? null });
  }
  return NextResponse.json({ invoices });
}
