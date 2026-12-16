// Slow: filter() reads every invoice for every line.
// One line of the bank's file.
export type BankLine = { id: string; reference: string; amount_cents: number };

// An invoice still waiting for its payment. The number is unique.
export type OpenInvoice = { id: number; number: string; amount_cents: number };

export type Match = { lineId: string; invoiceId: number | null };

export function matchPayments(lines: BankLine[], invoices: OpenInvoice[]): Match[] {
  const matches: Match[] = [];
  for (const line of lines) {
    const [invoice] = invoices.filter((open) => open.number === line.reference && open.amount_cents === line.amount_cents);
    matches.push({ lineId: line.id, invoiceId: invoice ? invoice.id : null });
  }
  return matches;
}
