import { createHmac, timingSafeEqual } from "node:crypto";
import { getDb } from "@/lib/db";

const { UNSUBSCRIBE_SECRET } = process.env;

function sign(userId: number): string {
  if (!UNSUBSCRIBE_SECRET) throw new Error("UNSUBSCRIBE_SECRET is not set");
  return createHmac("sha256", UNSUBSCRIBE_SECRET).update(String(userId)).digest("hex");
}

// A signed, stateless link that turns product emails off for one user, with no sign-in.
export function unsubscribeLink(userId: number): string {
  return `${process.env.APP_URL ?? "http://localhost:3000"}/api/unsubscribe?u=${userId}&sig=${sign(userId)}`;
}

export function unsubscribe(token: string, userId?: number): boolean {
  if (!userId) return false;
  const want = Buffer.from(sign(userId));
  const got = Buffer.from(token);
  if (want.length !== got.length || !timingSafeEqual(want, got)) return false;
  getDb().prepare("UPDATE users SET marketing_emails = 0 WHERE id = ?").run(userId);
  return true;
}
