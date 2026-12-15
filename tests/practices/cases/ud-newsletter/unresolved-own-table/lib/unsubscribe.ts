import { randomBytes } from "node:crypto";
import { getDb } from "@/lib/db";

getDb().exec("CREATE TABLE IF NOT EXISTS unsubscribe_tokens (token TEXT PRIMARY KEY, user_id INTEGER NOT NULL)");
getDb().exec("CREATE TABLE IF NOT EXISTS newsletter_optouts (user_id INTEGER PRIMARY KEY)");

// A link that turns product emails off for one user, with no sign-in.
export function unsubscribeLink(userId: number): string {
  const token = randomBytes(24).toString("hex");
  getDb().prepare("INSERT INTO unsubscribe_tokens (token, user_id) VALUES (?, ?)").run(token, userId);
  return `${process.env.APP_URL ?? "http://localhost:3000"}/api/unsubscribe?token=${token}`;
}

export function unsubscribe(token: string): boolean {
  const row = getDb().prepare("SELECT user_id FROM unsubscribe_tokens WHERE token = ?").get(token) as { user_id: number } | undefined;
  if (!row) return false;
  getDb().prepare("INSERT OR IGNORE INTO newsletter_optouts (user_id) VALUES (?)").run(row.user_id);
  return true;
}
