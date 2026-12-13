// The signed-in user's own data as a JSON download: profile, projects and invoices.
import { NextResponse } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { getDb } from "@/lib/db";

export async function GET() {
  const user = await getCurrentUser();
  if (!user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const db = getDb();
  const profile = db
    .prepare("SELECT id, email, name, bio, avatar_url, timezone, locale, marketing_emails, role FROM users WHERE id = ?")
    .get(user.id);
  const projects = db.prepare("SELECT id, name, created_at FROM projects WHERE owner_id = ? ORDER BY id").all(user.id);
  const invoices = db
    .prepare("SELECT id, project_id, number, amount_cents, status, created_at FROM invoices WHERE owner_id = ? ORDER BY id")
    .all(user.id);

  const body = { exported_at: new Date().toISOString(), profile, projects, invoices };
  return new NextResponse(JSON.stringify(body, null, 2), {
    headers: { "content-type": "application/json", "content-disposition": 'attachment; filename="ledgerly-export.json"' },
  });
}
