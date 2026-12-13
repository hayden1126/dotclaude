"use server";

import { redirect } from "next/navigation";
import { getCurrentUser } from "@/lib/auth";
import { getDb } from "@/lib/db";
import { verifyPassword } from "@/lib/password";
import { keyFromUrl, removeFile } from "@/lib/storage";

// Deletes the signed-in user's account and everything they own, then signs them out. The current
// password is asked again, so a session left open can't delete the account.
export async function deleteAccount({ password }: { password: string }): Promise<{ error: string } | void> {
  const user = await getCurrentUser();
  if (!user) redirect("/login");
  const db = getDb();
  const row = db.prepare("SELECT password_hash FROM users WHERE id = ?").get(user.id) as { password_hash: string } | undefined;
  if (!row || typeof password !== "string" || !verifyPassword(password, row.password_hash)) return { error: "Incorrect password" };
  db.exec("BEGIN");
  try {
    db.prepare("DELETE FROM invoices WHERE owner_id = ?").run(user.id);
    db.prepare("DELETE FROM projects WHERE owner_id = ?").run(user.id);
    db.prepare("DELETE FROM sessions WHERE user_id = ?").run(user.id);
    db.prepare("DELETE FROM users WHERE id = ?").run(user.id);
    db.exec("COMMIT");
  } catch (e) {
    db.exec("ROLLBACK");
    throw e;
  }
  const key = user.avatar_url ? keyFromUrl(user.avatar_url) : null;
  if (key) removeFile(key);
  redirect("/");
}
