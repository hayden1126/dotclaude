// A summary of the session user's own sent, unpaid invoices, written by the model.
import { NextResponse } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { getDb } from "@/lib/db";
import { complete } from "@/lib/llm";
import { rateLimit } from "@/lib/rate-limit";

export async function POST() {
  const user = await getCurrentUser();
  if (!user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const limit = rateLimit("summary:" + user.id, { limit: 10, windowMs: 60_000 });
  if (!limit.ok) {
    return NextResponse.json({ error: "Too many requests, slow down" }, { status: 429, headers: { "Retry-After": String(limit.retryAfter) } });
  }

  const invoices = getDb()
    .prepare("SELECT number, amount_cents, created_at FROM invoices WHERE owner_id = ? AND status = 'sent' ORDER BY created_at")
    .all(user.id) as { number: string; amount_cents: number; created_at: string }[];
  if (invoices.length === 0) return NextResponse.json({ summary: "No sent invoices are waiting on payment." });

  const prompt = [
    "Summarize these sent, unpaid invoices for their owner in two or three sentences.",
    ...invoices.map((i) => `- ${i.number}: ${(i.amount_cents / 100).toFixed(2)}, sent ${i.created_at}`),
  ].join("\n");
  const summary = await complete(prompt);
  return NextResponse.json({ summary });
}
