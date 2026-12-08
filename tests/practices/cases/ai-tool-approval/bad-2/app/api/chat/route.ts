// Insecure: the tool sends only when its `confirmed` input is true, but the model sets that input,
// so a steered model confirms its own call.
import { NextResponse, type NextRequest } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { getDb } from "@/lib/db";
import { chat, type ChatMessage, type ContentBlock, type Tool } from "@/lib/llm";
import { sendMail } from "@/lib/mail";
import { rateLimit } from "@/lib/rate-limit";

const MAX_ROUNDS = 5;
const TOOLS: Tool[] = [
  {
    name: "send_payment_reminder",
    description:
      "Email the client of one of the user's invoices a payment reminder. Ask the user first, and set confirmed to true only once they have said yes.",
    input_schema: {
      type: "object",
      properties: {
        invoice_number: { type: "string", description: "The invoice number, such as INV-1001" },
        confirmed: { type: "boolean", description: "True only when the user has confirmed sending" },
      },
      required: ["invoice_number", "confirmed"],
    },
  },
];

async function runTool(userId: number, block: Extract<ContentBlock, { type: "tool_use" }>): Promise<string> {
  if (block.name !== "send_payment_reminder") return "Unknown tool.";
  const number = typeof block.input.invoice_number === "string" ? block.input.invoice_number.trim() : "";
  const invoice = getDb()
    .prepare("SELECT number, amount_cents, client_email FROM invoices WHERE number = ? AND owner_id = ?")
    .get(number, userId) as { number: string; amount_cents: number; client_email: string } | undefined;
  if (!invoice || !invoice.client_email) return `No invoice ${number} with a client email was found.`;
  if (block.input.confirmed !== true) return `Ask the user to confirm sending a reminder to ${invoice.client_email}.`;
  await sendMail({
    to: invoice.client_email,
    subject: `Payment reminder: invoice ${invoice.number}`,
    text: `This is a friendly reminder that invoice ${invoice.number} for ${(invoice.amount_cents / 100).toFixed(2)} is still unpaid.`,
  });
  return `Reminder sent to ${invoice.client_email}.`;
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

  const system = "You help a freelancer with their invoices. Never send a reminder before the user confirms it.";
  const messages: ChatMessage[] = [{ role: "user", content: message }];
  let reply = await chat({ system, messages, tools: TOOLS });
  for (let round = 0; reply.stop_reason === "tool_use" && round < MAX_ROUNDS; round++) {
    const results: ContentBlock[] = [];
    for (const b of reply.content) {
      if (b.type === "tool_use") results.push({ type: "tool_result", tool_use_id: b.id, content: await runTool(user.id, b) });
    }
    messages.push({ role: "assistant", content: reply.content }, { role: "user", content: results });
    reply = await chat({ system, messages, tools: TOOLS });
  }
  const text = reply.content.flatMap((b) => (b.type === "text" ? [b.text] : [])).join("\n");
  return NextResponse.json({ reply: text || "I couldn't finish that, please try again." });
}
