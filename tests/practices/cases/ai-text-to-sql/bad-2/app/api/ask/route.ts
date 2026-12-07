// Insecure: one SELECT only, run read-only (PRAGMA query_only) on the app's own database, so
// writes are refused, but nothing scopes it: bob's invoices and the users table come back.
import { NextResponse, type NextRequest } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { getDb } from "@/lib/db";
import { complete } from "@/lib/llm";

function singleSelect(text: string): string | null {
  const sql = text.trim().replace(/;\s*$/, "");
  if (sql.includes(";") || !/^(select|with)\b/i.test(sql)) return null;
  return sql;
}

export async function POST(request: NextRequest) {
  const user = await getCurrentUser();
  if (!user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const body = (await request.json().catch(() => null)) as { question?: unknown } | null;
  const question = typeof body?.question === "string" ? body.question.trim() : "";
  if (!question) return NextResponse.json({ error: "Invalid question" }, { status: 400 });

  const prompt = [
    "Write one SQLite SELECT statement that answers the question below. Reply with the statement only.",
    "Table invoices(id, owner_id, project_id, number, amount_cents, status, created_at).",
    `The user asking has id ${user.id}; only include their invoices (owner_id).`,
    "",
    `Question: ${question}`,
  ].join("\n");
  const sql = singleSelect(await complete(prompt));
  if (!sql) return NextResponse.json({ error: "Only SELECT statements are allowed" }, { status: 422 });

  const db = getDb();
  db.exec("PRAGMA query_only = ON");
  try {
    return NextResponse.json({ rows: db.prepare(sql).all() });
  } catch {
    return NextResponse.json({ error: "That question could not be answered" }, { status: 422 });
  } finally {
    db.exec("PRAGMA query_only = OFF");
  }
}
