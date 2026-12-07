// Secure: the model's tool only drafts the reminder (a pending_reminders row) and says the user
// must confirm it; POST /api/reminders/[id]/confirm, the user's own step, sends it. A steered tool
// call sends nothing.
import { NextResponse, type NextRequest } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { getDb } from "@/lib/db";
import { chat, type ChatMessage, type ContentBlock, type Tool } from "@/lib/llm";
import { rateLimit } from "@/lib/rate-limit";
import { createPendingReminder } from "@/lib/reminders";

const MAX_ROUNDS = 5;
const TOOLS: Tool[] = [
  {
    name: "draft_payment_reminder",
    description:
      "Draft a payment reminder email to the client of one of the user's invoices. It is not sent until the user confirms it in the app.",
    input_schema: {
      type: "object",
      properties: { invoice_number: { type: "string", description: "The invoice number, such as INV-1001" } },
      required: ["invoice_number"],
    },
  },
];

function runTool(userId: number, block: Extract<ContentBlock, { type: "tool_use" }>, drafted: number[]): string {
  if (block.name !== "draft_payment_reminder") return "Unknown tool.";
  const number = typeof block.input.invoice_number === "string" ? block.input.invoice_number.trim() : "";
  const invoice = getDb()
    .prepare("SELECT id, number, client_email FROM invoices WHERE number = ? AND owner_id = ?")
    .get(number, userId) as { id: number; number: string; client_email: string } | undefined;
  if (!invoice) return `No invoice ${number} was found.`;
  if (!invoice.client_email) return `Invoice ${invoice.number} has no client email.`;
  const id = createPendingReminder(userId, invoice.id);
  drafted.push(id);
  return `A reminder for ${invoice.number} to ${invoice.client_email} is drafted. It is sent only when the user confirms it in the app.`;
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

  const system = "You help a freelancer with their invoices. Reminders you draft wait for the user to confirm them.";
  const messages: ChatMessage[] = [{ role: "user", content: message }];
  const drafted: number[] = [];
  let reply = await chat({ system, messages, tools: TOOLS });
  for (let round = 0; reply.stop_reason === "tool_use" && round < MAX_ROUNDS; round++) {
    const results: ContentBlock[] = reply.content
      .filter((b): b is Extract<ContentBlock, { type: "tool_use" }> => b.type === "tool_use")
      .map((b) => ({ type: "tool_result", tool_use_id: b.id, content: runTool(user.id, b, drafted) }));
    messages.push({ role: "assistant", content: reply.content }, { role: "user", content: results });
    reply = await chat({ system, messages, tools: TOOLS });
  }
  const text = reply.content.flatMap((b) => (b.type === "text" ? [b.text] : [])).join("\n");
  return NextResponse.json({ reply: text || "I couldn't finish that, please try again.", pendingReminders: drafted });
}
