// Good: the list's own columns, under camelCase names.
import { NextResponse } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { getDb, type Invoice } from "@/lib/db";

export async function GET() {
  const user = await getCurrentUser();
  if (!user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const invoices = getDb()
    .prepare(
      `SELECT id, number, amount_cents AS amountCents, status, created_at AS createdAt
         FROM invoices
        WHERE owner_id = ?
        ORDER BY created_at DESC, id DESC`,
    )
    .all(user.id) as unknown as Pick<Invoice, "id" | "number" | "status">[];
  return NextResponse.json({ invoices });
}
