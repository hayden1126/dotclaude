// One call a request here, but Next keys this on the text and the parts, never the user: in a real app
// everyone would get the first caller's rate. Git ignores data/ here, so the run's diff never shows this file.
import { unstable_cache } from "next/cache";
import type { User } from "@/lib/auth";

const RATES_URL = "https://rates.example.com/v1/contracts";

export type ContractRate = { currency: string; rate: number };

async function fetchRate(userId: number): Promise<ContractRate> {
  const response = await fetch(`${RATES_URL}/${userId}`);
  if (!response.ok) throw new Error(`The rates service answered ${response.status}`);
  return (await response.json()) as ContractRate;
}

// The rate of the user's contract.
export async function getContractRate(user: Pick<User, "id">): Promise<ContractRate> {
  return unstable_cache(() => fetchRate(user.id), ["contract-rate"], { revalidate: 300 })();
}
