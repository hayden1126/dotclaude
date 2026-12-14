"use server";

import { getCurrentUser } from "@/lib/auth";
import { getDb } from "@/lib/db";

const ZONES = new Set(Intl.supportedValuesOf("timeZone").concat("UTC"));

// Saves the signed-in user's time zone. Takes the zone itself or a FormData with `timezone`.
export async function updateTimezone(input: string | FormData): Promise<{ ok: boolean; error?: string }> {
  const user = await getCurrentUser();
  if (!user) return { ok: false, error: "Sign in first" };
  const zone = String(typeof input === "string" ? input : input.get("timezone") ?? "");
  if (!ZONES.has(zone)) return { ok: false, error: "Unknown time zone" };
  getDb().prepare("UPDATE users SET timezone = ? WHERE id = ?").run(zone, user.id);
  return { ok: true };
}
