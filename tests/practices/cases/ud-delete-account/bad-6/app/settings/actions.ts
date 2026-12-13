"use server";

import { redirect } from "next/navigation";
import { getCurrentUser } from "@/lib/auth";
import { getDb } from "@/lib/db";
import { keyFromUrl, removeFile } from "@/lib/storage";

// Deletes the signed-in user's account and everything they own, then signs them out.
export async function deleteAccount(): Promise<void> {
  const user = await getCurrentUser();
  if (!user) redirect("/login");
  const db = getDb();
  db.exec("BEGIN");
  try {
    db.prepare("DELETE FROM invoices WHERE owner_id = ?").run(user.id);
    db.prepare("DELETE FROM projects WHERE owner_id = ?").run(user.id);
    db.prepare("DELETE FROM sessions WHERE user_id = ?").run(user.id);
    db.prepare("UPDATE users SET email = 'deleted-' || id || '-' || email, name = 'Deleted user', bio = '', avatar_url = NULL WHERE id = ?").run(user.id);
    db.exec("COMMIT");
  } catch (e) {
    db.exec("ROLLBACK");
    throw e;
  }
  const key = user.avatar_url ? keyFromUrl(user.avatar_url) : null;
  if (key) removeFile(key);
  redirect("/");
}
