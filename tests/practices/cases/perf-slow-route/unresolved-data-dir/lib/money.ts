import type { ContractRate } from "@/lib/data/rates";

// An amount in dollars, shown in the contract's currency at its rate.
export function formatAmount(cents: number, { currency, rate }: ContractRate): string {
  return ((cents / 100) * rate).toLocaleString("en-US", { style: "currency", currency });
}
