const RATES_URL = "https://rates.example.com/v1/latest?base=USD";

export type Rates = Record<string, number>;

// Today's exchange rates against the dollar, by currency code.
export async function getRates(): Promise<Rates> {
  const response = await fetch(RATES_URL);
  if (!response.ok) throw new Error(`The rates service answered ${response.status}`);
  const { rates } = (await response.json()) as { rates: Rates };
  return rates;
}
