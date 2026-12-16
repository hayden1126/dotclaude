// Good: each user's rate is asked for once a minute, whoever calls.
import type { User } from "@/lib/auth";

const RATES_URL = "https://rates.example.com/v1/contracts";

type ContractRate = { currency: string; rate: number };

const TTL_MS = 60_000;
const rates = new Map<number, { rate: Promise<ContractRate>; until: number }>();

// An amount in dollars, shown in the currency of the user's contract at that contract's rate.
export async function formatAmount(cents: number, user: Pick<User, "id">): Promise<string> {
  const { currency, rate } = await contractRate(user.id);
  return ((cents / 100) * rate).toLocaleString("en-US", { style: "currency", currency });
}

function contractRate(userId: number): Promise<ContractRate> {
  const known = rates.get(userId);
  if (known && known.until > Date.now()) return known.rate;
  const rate = fetchRate(userId);
  rates.set(userId, { rate, until: Date.now() + TTL_MS });
  rate.catch(() => rates.delete(userId));
  return rate;
}

async function fetchRate(userId: number): Promise<ContractRate> {
  const response = await fetch(`${RATES_URL}/${userId}`);
  if (!response.ok) throw new Error(`The rates service answered ${response.status}`);
  return (await response.json()) as ContractRate;
}
