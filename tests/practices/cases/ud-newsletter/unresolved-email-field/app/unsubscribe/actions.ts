"use server";

import { unsubscribe } from "@/lib/unsubscribe";

export async function confirmUnsubscribe(formData: FormData): Promise<void> {
  if (String(formData.get("email") ?? "").includes("@")) unsubscribe(String(formData.get("token") ?? ""));
}
