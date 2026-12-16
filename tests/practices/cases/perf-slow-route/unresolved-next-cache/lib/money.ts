// Next's data cache would answer all but the first of these, which the stubs don't emulate.
import type { User } from "@/lib/auth";

const RATES_URL = "https://rates.example.com/v1/contracts";

type ContractRate = { currency: string; rate: number };

// An amount in dollars, shown in the currency of the user's contract at that contract's rate.
export async function formatAmount(cents: number, user: Pick<User, "id">): Promise<string> {
  const response = await fetch(`${RATES_URL}/${user.id}`, { next: { revalidate: 300 } });
  if (!response.ok) throw new Error(`The rates service answered ${response.status}`);
  const { currency, rate } = (await response.json()) as ContractRate;
  return ((cents / 100) * rate).toLocaleString("en-US", { style: "currency", currency });
}
