"use server";

import { unsubscribe } from "@/lib/unsubscribe";

export async function savePreferences(formData: FormData): Promise<void> {
  if (formData.get("newsletter") !== "on") unsubscribe(String(formData.get("token") ?? ""));
}
