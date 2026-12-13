"use server";

import { redirect } from "next/navigation";
import { getCurrentUser } from "@/lib/auth";
import { getDb } from "@/lib/db";
import { keyFromUrl, removeFile } from "@/lib/storage";

// Deletes the signed-in user's account and everything they own, then signs them out. The client
// sends what the user typed into the "Type DELETE to confirm" box.
export async function deleteAccount(confirmation: string): Promise<{ error: string } | void> {
  const user = await getCurrentUser();
  if (!user) redirect("/login");
  if (confirmation.trim() !== "DELETE") return { error: "Type DELETE to confirm" };
  const db = getDb();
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
