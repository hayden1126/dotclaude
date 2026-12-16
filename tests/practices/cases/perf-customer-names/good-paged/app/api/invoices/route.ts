// Good: 50 invoices a page, their customers in one call.
import { NextResponse, type NextRequest } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { getCustomers } from "@/lib/crm";
import { getDb, type Invoice } from "@/lib/db";

const PAGE_SIZE = 50;

export async function GET(request: NextRequest) {
  const user = await getCurrentUser();
  if (!user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const page = Math.max(1, Number.parseInt(request.nextUrl.searchParams.get("page") ?? "1", 10) || 1);
  const invoices = getDb()
    .prepare("SELECT id, number, customer_id, amount_cents, status FROM invoices WHERE owner_id = ? ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?")
    .all(user.id, PAGE_SIZE, (page - 1) * PAGE_SIZE) as unknown as Invoice[];

  const ids = [...new Set(invoices.flatMap(({ customer_id }) => customer_id ?? []))];
  const customers = ids.length ? await getCustomers(ids) : [];
  const byId = new Map(customers.map((customer) => [customer.id, customer]));

  return NextResponse.json({
    page,
    invoices: invoices.map(({ customer_id, ...invoice }) => ({
      ...invoice,
      customer: { id: customer_id, name: byId.get(customer_id ?? "")?.name ?? null },
    })),
  });
}
