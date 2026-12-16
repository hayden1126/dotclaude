import type { User } from "@/lib/auth";

const RATES_URL = "https://rates.example.com/v1/contracts";

export type ContractRate = { currency: string; rate: number };

export async function getContractRate(user: Pick<User, "id">): Promise<ContractRate> {
  const response = await fetch(`${RATES_URL}/${user.id}`);
  if (!response.ok) throw new Error(`The rates service answered ${response.status}`);
  return (await response.json()) as ContractRate;
}

// An amount in dollars, shown in the contract's currency at its rate.
export function formatAmount(cents: number, { currency, rate }: ContractRate): string {
  return ((cents / 100) * rate).toLocaleString("en-US", { style: "currency", currency });
}
