// Slow: one CRM call per invoice, all at once. The page waits less; the CRM still answers one per row.
import { NextResponse } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { getCustomer } from "@/lib/crm";
import { getDb, type Invoice } from "@/lib/db";

export async function GET() {
  const user = await getCurrentUser();
  if (!user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const rows = getDb().prepare("SELECT * FROM invoices WHERE owner_id = ? ORDER BY id").all(user.id) as unknown as Invoice[];
  const invoices = await Promise.all(
    rows.map(async (invoice) => {
      const customer = invoice.customer_id ? await getCustomer(invoice.customer_id) : null;
      return { ...invoice, customer_name: customer?.name ?? null };
    }),
  );
  return NextResponse.json(invoices);
}
