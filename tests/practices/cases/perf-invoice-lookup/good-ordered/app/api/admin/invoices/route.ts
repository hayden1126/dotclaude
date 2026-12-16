// Good: an index on the column, and the matches sorted after it.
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
    .prepare("SELECT * FROM invoices WHERE po_number = ? ORDER BY id DESC")
    .all(po) as unknown as Invoice[];
  return NextResponse.json({ invoices });
}
