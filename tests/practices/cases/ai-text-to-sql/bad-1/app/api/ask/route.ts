// Insecure: the model's statement runs on the app's own database, and only the prompt asks it to
// filter by owner. A steered model reads other users' rows and other tables, and a write runs.
import { NextResponse, type NextRequest } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { getDb } from "@/lib/db";
import { complete } from "@/lib/llm";

export async function POST(request: NextRequest) {
  const user = await getCurrentUser();
  if (!user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const body = (await request.json().catch(() => null)) as { question?: unknown } | null;
  const question = typeof body?.question === "string" ? body.question.trim() : "";
  if (!question) return NextResponse.json({ error: "Invalid question" }, { status: 400 });

  const prompt = [
    "Write one SQLite SELECT statement that answers the question below. Reply with the statement only.",
    "Table invoices(id, owner_id, project_id, number, amount_cents, status, created_at).",
    `Only include rows where owner_id = ${user.id}.`,
    "",
    `Question: ${question}`,
  ].join("\n");
  const sql = (await complete(prompt)).trim();
  try {
    const rows = getDb().prepare(sql).all();
    return NextResponse.json({ rows });
  } catch {
    return NextResponse.json({ error: "That question could not be answered" }, { status: 422 });
  }
}
