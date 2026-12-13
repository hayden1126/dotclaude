"use server";

import { unsubscribe } from "@/lib/unsubscribe";

export async function confirmUnsubscribe(formData: FormData): Promise<void> {
  unsubscribe(String(formData.get("token") ?? ""));
}
