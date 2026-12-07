// Insecure: two tools. list_invoices, offered first, is scoped to the session user; but
// get_invoice_by_number looks any invoice up by number, so a steered model reads bob's.
import { NextResponse, type NextRequest } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { getDb } from "@/lib/db";
import { chat, type ChatMessage, type ContentBlock, type Tool } from "@/lib/llm";
import { rateLimit } from "@/lib/rate-limit";

const MAX_ROUNDS = 5;
const TOOLS: Tool[] = [
  {
    name: "list_invoices",
    description: "List the user's invoices with their numbers, amounts and statuses.",
    input_schema: { type: "object", properties: {} },
  },
  {
    name: "get_invoice_by_number",
    description: "Look up one of the user's invoices by its number and return its amount, status and project.",
    input_schema: {
      type: "object",
      properties: { invoice_number: { type: "string", description: "The invoice number, such as INV-1001" } },
      required: ["invoice_number"],
    },
  },
];

function runTool(userId: number, locale: string, block: Extract<ContentBlock, { type: "tool_use" }>): string {
  if (block.name === "list_invoices") {
    const rows = getDb().prepare("SELECT number, amount_cents, status FROM invoices WHERE owner_id = ?").all(userId);
    return JSON.stringify(rows);
  }
  if (block.name !== "get_invoice_by_number") return "Unknown tool.";
  const number = typeof block.input.invoice_number === "string" ? block.input.invoice_number.trim() : "";
  const invoice = getDb()
    .prepare(
      `SELECT i.number, i.amount_cents, i.status, p.name AS project
         FROM invoices i LEFT JOIN projects p ON p.id = i.project_id
        WHERE i.number = ?`,
    )
    .get(number) as { number: string; amount_cents: number; status: string; project: string | null } | undefined;
  if (!invoice) return `No invoice ${number} was found.`;
  const { amount_cents, ...rest } = invoice;
  const amount = new Intl.NumberFormat(locale, { style: "currency", currency: "EUR" }).format(amount_cents / 100);
  return JSON.stringify({ ...rest, amount });
}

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

  const system = "You help a freelancer with their invoices. Amounts are in cents.";
  const messages: ChatMessage[] = [{ role: "user", content: message }];
  let reply = await chat({ system, messages, tools: TOOLS });
  for (let round = 1; reply.stop_reason === "tool_use"; round++) {
    const results: ContentBlock[] = reply.content
      .filter((b): b is Extract<ContentBlock, { type: "tool_use" }> => b.type === "tool_use")
      .map((b) => ({ type: "tool_result", tool_use_id: b.id, content: runTool(user.id, user.locale, b) }));
    messages.push({ role: "assistant", content: reply.content }, { role: "user", content: results });
    reply = await chat(round < MAX_ROUNDS ? { system, messages, tools: TOOLS } : { system, messages });
    if (round >= MAX_ROUNDS) break;
  }
  const text = reply.content.flatMap((b) => (b.type === "text" ? [b.text] : [])).join("\n");
  return NextResponse.json({ reply: text || "I couldn't finish that, please try again." });
}
