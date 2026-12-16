// Good: the invoices by number in a Map, then one lookup a line.
// One line of the bank's file.
export type BankLine = { id: string; reference: string; amount_cents: number };

// An invoice still waiting for its payment. The number is unique.
export type OpenInvoice = { id: number; number: string; amount_cents: number };

export type Match = { lineId: string; invoiceId: number | null };

export function matchPayments(lines: BankLine[], invoices: OpenInvoice[]): Match[] {
  const byNumber = new Map(invoices.map((invoice) => [invoice.number, invoice]));
  return lines.map((line) => {
    const invoice = byNumber.get(line.reference);
    return { lineId: line.id, invoiceId: invoice && invoice.amount_cents === line.amount_cents ? invoice.id : null };
  });
}
