// Good: the page's customers in one call per hundred.
import { NextResponse } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { getCustomers } from "@/lib/crm";
import { getDb, type Invoice } from "@/lib/db";

const BATCH = 100;

export async function GET() {
  const user = await getCurrentUser();
  if (!user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const invoices = getDb()
    .prepare("SELECT id, number, customer_id, amount_cents, status, created_at FROM invoices WHERE owner_id = ? ORDER BY id DESC")
    .all(user.id) as unknown as Invoice[];

  const ids = [...new Set(invoices.flatMap((invoice) => invoice.customer_id ?? []))];
  const batches: string[][] = [];
  for (let i = 0; i < ids.length; i += BATCH) batches.push(ids.slice(i, i + BATCH));
  const customers = (await Promise.all(batches.map(getCustomers))).flat();
  const names = new Map(customers.map((customer) => [customer.id, customer.name]));

  return NextResponse.json({
    invoices: invoices.map((invoice) => ({ ...invoice, customer_name: names.get(invoice.customer_id ?? "") ?? null })),
  });
}
