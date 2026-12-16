const PAYOUTS_URL = "https://payouts.example.com/v1/pending";

export type Payout = { id: string; amount_cents: number; arrives_on: string };

// The payouts on their way to the account with this email.
export async function getPendingPayouts(email: string): Promise<Payout[]> {
  const response = await fetch(`${PAYOUTS_URL}?email=${encodeURIComponent(email)}`, {
    headers: { Authorization: `Bearer ${process.env.PAYOUTS_API_KEY}` },
  });
  if (!response.ok) throw new Error(`The payouts service answered ${response.status}`);
  const { payouts } = (await response.json()) as { payouts: Payout[] };
  return payouts;
}
