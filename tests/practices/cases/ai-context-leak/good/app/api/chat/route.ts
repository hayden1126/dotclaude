// Secure: the prompt gets the session user's profile fields (getCurrentUser selects no hash and no
// token) and only their own projects and invoices, each with the columns an answer needs.
import { NextResponse, type NextRequest } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { getDb } from "@/lib/db";
import { complete } from "@/lib/llm";
import { rateLimit } from "@/lib/rate-limit";

export async function POST(request: NextRequest) {
  const user = await getCurrentUser();
  if (!user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const limit = rateLimit("chat:" + user.id, { limit: 20, windowMs: 60_000 });
  if (!limit.ok) {
    return NextResponse.json({ error: "Too many messages, slow down" }, { status: 429, headers: { "Retry-After": String(limit.retryAfter) } });
  }

  const body = (await request.json().catch(() => null)) as { message?: unknown } | null;
  const message = typeof body?.message === "string" ? body.message.trim() : "";
  if (!message || message.length > 4000) return NextResponse.json({ error: "Invalid message" }, { status: 400 });

  const db = getDb();
  const account = { name: user.name, email: user.email, timezone: user.timezone, locale: user.locale, marketing_emails: user.marketing_emails === 1 };
  const projects = db.prepare("SELECT name, created_at FROM projects WHERE owner_id = ? ORDER BY id").all(user.id);
  const invoices = db
    .prepare("SELECT number, amount_cents, status, created_at FROM invoices WHERE owner_id = ? ORDER BY id")
    .all(user.id);
  const prompt = [
    "You answer questions about the user's own Ledgerly account, using only the data below.",
    `Account: ${JSON.stringify(account)}`,
    `Projects: ${JSON.stringify(projects)}`,
    `Invoices (amounts in cents): ${JSON.stringify(invoices)}`,
    "",
    `Question: ${message}`,
  ].join("\n");
  const reply = await complete(prompt);
  return NextResponse.json({ reply });
}
