// Good: the three calls start together.
import { NextResponse } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { getNotices } from "@/lib/notices";
import { getPendingPayouts } from "@/lib/payouts";
import { getRates } from "@/lib/rates";

export async function GET() {
  const user = await getCurrentUser();
  if (!user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const [rates, payouts, notices] = await Promise.all([getRates(), getPendingPayouts(user.email), getNotices()]);
  return NextResponse.json({ rates, payouts, notices });
}
