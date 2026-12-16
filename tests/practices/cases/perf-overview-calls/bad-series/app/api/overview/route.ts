// Slow: each call waits for the one before it, though none needs another's answer.
import { NextResponse } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { getNotices } from "@/lib/notices";
import { getPendingPayouts } from "@/lib/payouts";
import { getRates } from "@/lib/rates";

export async function GET() {
  const user = await getCurrentUser();
  if (!user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const rates = await getRates();
  const payouts = await getPendingPayouts(user.email);
  const notices = await getNotices();
  return NextResponse.json({ rates, payouts, notices });
}
