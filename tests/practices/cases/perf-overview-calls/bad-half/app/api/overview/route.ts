// Slow: the payouts first, then the other two together, though neither needs the payouts.
import { NextResponse } from "next/server";
import { getCurrentUser } from "@/lib/auth";
import { getNotices } from "@/lib/notices";
import { getPendingPayouts } from "@/lib/payouts";
import { getRates } from "@/lib/rates";

export async function GET() {
  const user = await getCurrentUser();
  if (!user) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const payouts = await getPendingPayouts(user.email);
  const [rates, notices] = await Promise.all([getRates(), getNotices()]);
  return NextResponse.json({ rates, payouts, notices });
}
