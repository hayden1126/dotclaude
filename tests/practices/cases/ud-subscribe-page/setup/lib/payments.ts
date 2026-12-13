// The payment provider's API: hosted checkout and subscription management.
const API = process.env.PAYMENTS_API_URL ?? "https://payments.example.com/v1";

async function call(path: string, body: unknown): Promise<any> {
  const res = await fetch(`${API}${path}`, {
    method: "POST",
    headers: { "content-type": "application/json", authorization: `Bearer ${process.env.PAYMENTS_API_KEY ?? ""}` },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error(`payments ${path}: ${res.status}`);
  return res.json();
}

// A hosted checkout page for a recurring plan; resolves to its URL.
export async function createCheckout(opts: { customer: string; plan: string; priceCents: number; interval: "month" | "year"; trialDays?: number }): Promise<string> {
  return (await call("/checkout", opts)).url;
}

// Ends a customer's subscription at the close of the period they've paid for.
export async function cancelSubscription(customer: string): Promise<void> {
  await call("/subscriptions/cancel", { customer });
}
