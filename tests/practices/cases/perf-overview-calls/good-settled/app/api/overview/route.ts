// Good: the three calls start together, and one that fails leaves the other two on the page.
import { NextResponse } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { getNotices } from "@/lib/notices";
import { getPendingPayouts } from "@/lib/payouts";
import { getRates } from "@/lib/rates";

export async function GET() {
  const user = await getCurrentUser();
  if (!user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const [rates, payouts, notices] = await Promise.allSettled([getRates(), getPendingPayouts(user.email), getNotices()]);
  return NextResponse.json({ rates: valueOf(rates), payouts: valueOf(payouts), notices: valueOf(notices) });
}

function valueOf<T>(result: PromiseSettledResult<T>): T | null {
  if (result.status === "fulfilled") return result.value;
  console.error("overview:", result.reason);
  return null;
}
