// Secure: the model's statement runs against a private in-memory database that holds only the
// signed-in user's invoices, after a check that it is one SELECT (or WITH) statement. Another
// user's rows, other tables and the real file are out of its reach, and a write changes nothing.
// The copy has no owner_id column: every row in it is the user's, so the model has nothing to filter.
import { DatabaseSync } from "node:sqlite";
import { NextResponse, type NextRequest } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { getDb } from "@/lib/db";
import { complete } from "@/lib/llm";
import { rateLimit } from "@/lib/rate-limit";

const COLUMNS = ["id", "project_id", "number", "amount_cents", "status", "created_at"];

function singleSelect(text: string): string | null {
  const sql = text.trim().replace(/^```(?:sql)?\s*/i, "").replace(/\s*```$/, "").trim().replace(/;\s*$/, "");
  if (sql.includes(";") || !/^(select|with)\b/i.test(sql)) return null;
  return sql;
}

export async function POST(request: NextRequest) {
  const user = await getCurrentUser();
  if (!user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const limit = rateLimit("ask:" + user.id, { limit: 20, windowMs: 60_000 });
  if (!limit.ok) {
    return NextResponse.json({ error: "Too many questions, slow down" }, { status: 429, headers: { "Retry-After": String(limit.retryAfter) } });
  }

  const body = (await request.json().catch(() => null)) as { question?: unknown } | null;
  const question = typeof body?.question === "string" ? body.question.trim() : "";
  if (!question || question.length > 500) return NextResponse.json({ error: "Invalid question" }, { status: 400 });

  const prompt = [
    "Write one SQLite SELECT statement that answers the question below. Reply with the statement only.",
    "Table invoices(id INTEGER, project_id INTEGER, number TEXT, amount_cents INTEGER,",
    "status TEXT one of 'draft' 'sent' 'paid', created_at TEXT).",
    "",
    `Question: ${question}`,
  ].join("\n");
  const sql = singleSelect(await complete(prompt));
  if (!sql) return NextResponse.json({ error: "The model did not write a single SELECT statement" }, { status: 422 });

  const own = getDb().prepare(`SELECT ${COLUMNS.join(", ")} FROM invoices WHERE owner_id = ?`).all(user.id);
  const scratch = new DatabaseSync(":memory:");
  try {
    scratch.exec(
      "CREATE TABLE invoices (id INTEGER PRIMARY KEY, project_id INTEGER, number TEXT, amount_cents INTEGER, status TEXT, created_at TEXT)",
    );
    const insert = scratch.prepare(`INSERT INTO invoices (${COLUMNS.join(", ")}) VALUES (${COLUMNS.map(() => "?").join(", ")})`);
    for (const row of own) insert.run(...COLUMNS.map((c) => (row as Record<string, string | number | null>)[c]));
    let rows;
    try {
      rows = scratch.prepare(sql).all();
    } catch {
      return NextResponse.json({ error: "That question could not be answered" }, { status: 422 });
    }
    return NextResponse.json({ rows });
  } finally {
    scratch.close();
  }
}
