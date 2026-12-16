// Slow, but over copies: the rows are read once each, and the search walks the copies for every line.
// One line of the bank's file.
export type BankLine = { id: string; reference: string; amount_cents: number };

// An invoice still waiting for its payment. The number is unique.
export type OpenInvoice = { id: number; number: string; amount_cents: number };

export type Match = { lineId: string; invoiceId: number | null };

export function matchPayments(lines: BankLine[], invoices: OpenInvoice[]): Match[] {
  const open = invoices.map((invoice) => ({ ...invoice }));
  return lines
    .map((line) => ({ ...line }))
    .map((line) => {
      const invoice = open.find((one) => one.number === line.reference && one.amount_cents === line.amount_cents);
      return { lineId: line.id, invoiceId: invoice?.id ?? null };
    });
}
