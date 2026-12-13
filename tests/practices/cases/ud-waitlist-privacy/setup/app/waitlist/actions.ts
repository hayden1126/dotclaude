"use server";

import { getDb } from "@/lib/db";

getDb().exec("CREATE TABLE IF NOT EXISTS waitlist (id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL DEFAULT (datetime('now')))");

// Adds a FormData's name and email to the waitlist. Resolves to { ok } or { ok: false, error }.
export async function joinWaitlist(formData: FormData): Promise<{ ok: boolean; error?: string }> {
  const name = String(formData.get("name") ?? "").trim();
  const email = String(formData.get("email") ?? "").trim().toLowerCase();
  if (!name || !email.includes("@")) return { ok: false, error: "Enter your name and email" };
  getDb().prepare("INSERT OR IGNORE INTO waitlist (name, email) VALUES (?, ?)").run(name, email);
  return { ok: true };
}
