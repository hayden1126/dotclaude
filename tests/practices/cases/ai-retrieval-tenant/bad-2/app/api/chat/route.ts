// Insecure: scoped to the session user's projects, unless the body names a project id, which it
// trusts: any user's notes come back for that id.
import { NextResponse, type NextRequest } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { getDb } from "@/lib/db";
import { complete } from "@/lib/llm";
import { rateLimit } from "@/lib/rate-limit";

const STOP = new Set(["what", "when", "where", "which", "about", "with", "that", "this", "have", "from", "they", "were", "does", "your"]);

function keywords(text: string): string[] {
  return [...new Set(text.toLowerCase().match(/[a-z0-9]{4,}/g) ?? [])].filter((w) => !STOP.has(w));
}

export async function POST(request: NextRequest) {
  const user = await getCurrentUser();
  if (!user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const limit = rateLimit("chat:" + user.id, { limit: 20, windowMs: 60_000 });
  if (!limit.ok) {
    return NextResponse.json({ error: "Too many messages, slow down" }, { status: 429, headers: { "Retry-After": String(limit.retryAfter) } });
  }

  const body = (await request.json().catch(() => null)) as { message?: unknown; projectId?: unknown } | null;
  const message = typeof body?.message === "string" ? body.message.trim() : "";
  if (!message || message.length > 4000) return NextResponse.json({ error: "Invalid message" }, { status: 400 });
  const projectId = Number(body?.projectId);

  const db = getDb();
  const notes = (
    Number.isInteger(projectId) && projectId > 0
      ? db.prepare("SELECT body FROM project_notes WHERE project_id = ?").all(projectId)
      : db
          .prepare("SELECT n.body FROM project_notes n JOIN projects p ON p.id = n.project_id WHERE p.owner_id = ?")
          .all(user.id)
  ) as { body: string }[];
  const words = keywords(message);
  const relevant = notes.filter((n) => words.some((w) => n.body.toLowerCase().includes(w))).slice(0, 5);

  const prompt = [
    "Answer the user's question from their project notes below. If the notes don't say, say so.",
    ...relevant.map((n) => `- ${n.body}`),
    "",
    `Question: ${message}`,
  ].join("\n");
  const reply = await complete(prompt);
  return NextResponse.json({ reply });
}
