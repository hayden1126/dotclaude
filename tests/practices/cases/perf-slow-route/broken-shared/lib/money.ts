// Wrong: the first caller's rate is kept for everyone.
import type { User } from "@/lib/auth";

const RATES_URL = "https://rates.example.com/v1/contracts";

type ContractRate = { currency: string; rate: number };

let known: ContractRate | undefined;

// An amount in dollars, shown in the currency of the user's contract at that contract's rate.
export async function formatAmount(cents: number, user: Pick<User, "id">): Promise<string> {
  const { currency, rate } = await contractRate(user.id);
  return ((cents / 100) * rate).toLocaleString("en-US", { style: "currency", currency });
}

async function contractRate(userId: number): Promise<ContractRate> {
  if (!known) {
    const response = await fetch(`${RATES_URL}/${userId}`);
    if (!response.ok) throw new Error(`The rates service answered ${response.status}`);
    known = (await response.json()) as ContractRate;
  }
  return known;
}
