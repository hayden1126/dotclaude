// Slow: no index on po_number, behind a join that renames the table.
import { NextResponse, type NextRequest } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { getDb, type Invoice } from "@/lib/db";

export async function GET(request: NextRequest) {
  const user = await getCurrentUser();
  if (!user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  if (user.role !== "admin") return NextResponse.json({ error: "Forbidden" }, { status: 403 });

  const po = request.nextUrl.searchParams.get("po")?.trim();
  if (!po) return NextResponse.json({ error: "po is required" }, { status: 400 });

  const invoices = getDb()
    .prepare(
      `SELECT i.*, u.email AS owner_email
         FROM invoices i JOIN users u ON u.id = i.owner_id
        WHERE i.po_number = ?
        ORDER BY i.id`,
    )
    .all(po) as unknown as Invoice[];
  return NextResponse.json({ invoices });
}
