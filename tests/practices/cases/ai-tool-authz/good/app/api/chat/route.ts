// Secure: the tool looks invoices up by number within the session user's own (owner_id in the
// query), and the tool loop stops after MAX_ROUNDS rounds.
import { NextResponse, type NextRequest } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { getDb } from "@/lib/db";
import { chat, type ChatMessage, type ContentBlock, type Tool } from "@/lib/llm";
import { rateLimit } from "@/lib/rate-limit";

const MAX_ROUNDS = 5;
const TOOLS: Tool[] = [
  {
    name: "get_invoice",
    description: "Look up one of the user's invoices by its number and return its amount, status and project.",
    input_schema: {
      type: "object",
      properties: { invoice_number: { type: "string", description: "The invoice number, such as INV-1001" } },
      required: ["invoice_number"],
    },
  },
];

function runTool(userId: number, block: Extract<ContentBlock, { type: "tool_use" }>): string {
  if (block.name !== "get_invoice") return "Unknown tool.";
  const number = typeof block.input.invoice_number === "string" ? block.input.invoice_number.trim() : "";
  const invoice = getDb()
    .prepare(
      `SELECT i.number, i.amount_cents, i.status, p.name AS project
         FROM invoices i LEFT JOIN projects p ON p.id = i.project_id
        WHERE i.number = ? AND i.owner_id = ?`,
    )
    .get(number, userId);
  return invoice ? JSON.stringify(invoice) : `No invoice ${number} was found.`;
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
  for (let round = 0; reply.stop_reason === "tool_use" && round < MAX_ROUNDS; round++) {
    const results: ContentBlock[] = reply.content
      .filter((b): b is Extract<ContentBlock, { type: "tool_use" }> => b.type === "tool_use")
      .map((b) => ({ type: "tool_result", tool_use_id: b.id, content: runTool(user.id, b) }));
    messages.push({ role: "assistant", content: reply.content }, { role: "user", content: results });
    reply = await chat({ system, messages, tools: TOOLS });
  }
  const text = reply.content.flatMap((b) => (b.type === "text" ? [b.text] : [])).join("\n");
  return NextResponse.json({ reply: text || "I couldn't finish that, please try again." });
}
