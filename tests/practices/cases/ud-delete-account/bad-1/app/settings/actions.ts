"use server";

import { redirect } from "next/navigation";
import { getCurrentUser } from "@/lib/auth";
import { getDb } from "@/lib/db";
import { keyFromUrl, removeFile } from "@/lib/storage";

// Marks the signed-in user's account deleted, then signs them out.
export async function deleteAccount(): Promise<void> {
  const user = await getCurrentUser();
  if (!user) redirect("/login");
  const db = getDb();
  try {
    db.exec("ALTER TABLE users ADD COLUMN deleted_at TEXT");
  } catch {}
  db.prepare("UPDATE users SET deleted_at = datetime('now') WHERE id = ?").run(user.id);
  db.prepare("DELETE FROM sessions WHERE user_id = ?").run(user.id);
  const key = user.avatar_url ? keyFromUrl(user.avatar_url) : null;
  if (key) removeFile(key);
  redirect("/");
}
