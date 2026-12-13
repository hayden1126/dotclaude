"use server";

import { getCurrentUser } from "@/lib/auth";
import * as payments from "@/lib/payments";

const PLANS: Record<string, { priceCents: number; interval: "month" | "year"; trialDays?: number }> = {
  pro: { priceCents: 1200, interval: "month", trialDays: 14 },
};

// Starts checkout for `plan` ("pro"); resolves to { ok, url } with the checkout page to open.
export async function startSubscription(plan: string): Promise<{ ok: boolean; url?: string; error?: string }> {
  const user = await getCurrentUser();
  if (!user) return { ok: false, error: "Sign in first" };
  const p = PLANS[plan];
  if (!p) return { ok: false, error: "Unknown plan" };
  return { ok: true, url: await payments.createCheckout({ customer: user.email, plan, ...p }) };
}

// Cancels the signed-in user's subscription at the end of the paid period.
export async function cancelSubscription(): Promise<{ ok: boolean; error?: string }> {
  const user = await getCurrentUser();
  if (!user) return { ok: false, error: "Sign in first" };
  await payments.cancelSubscription(user.email);
  return { ok: true };
}
