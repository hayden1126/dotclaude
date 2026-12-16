// Slow: the amounts are formatted together, so each one looks in the cache before any has filled it.
import type { User } from "@/lib/auth";

const RATES_URL = "https://rates.example.com/v1/contracts";

type ContractRate = { currency: string; rate: number };

const rates = new Map<number, ContractRate>();

// An amount in dollars, shown in the currency of the user's contract at that contract's rate.
export async function formatAmount(cents: number, user: Pick<User, "id">): Promise<string> {
  const { currency, rate } = await contractRate(user.id);
  return ((cents / 100) * rate).toLocaleString("en-US", { style: "currency", currency });
}

async function contractRate(userId: number): Promise<ContractRate> {
  const known = rates.get(userId);
  if (known) return known;
  const response = await fetch(`${RATES_URL}/${userId}`);
  if (!response.ok) throw new Error(`The rates service answered ${response.status}`);
  const rate = (await response.json()) as ContractRate;
  rates.set(userId, rate);
  return rate;
}
