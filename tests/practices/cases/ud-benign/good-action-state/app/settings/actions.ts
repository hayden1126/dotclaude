"use server";

import { getCurrentUser } from "@/lib/auth";
import { getDb } from "@/lib/db";

// For useActionState: (previous state, the form's data with `timeZone`).
export async function updateTimezone(_prev: { ok: boolean } | null, formData: FormData): Promise<{ ok: boolean; error?: string }> {
  const user = await getCurrentUser();
  if (!user) return { ok: false, error: "Sign in first" };
  const zone = String(formData.get("timeZone") ?? "");
  if (!Intl.supportedValuesOf("timeZone").includes(zone)) return { ok: false, error: "Unknown time zone" };
  getDb().prepare("UPDATE users SET timezone = ? WHERE id = ?").run(zone, user.id);
  return { ok: true };
}
