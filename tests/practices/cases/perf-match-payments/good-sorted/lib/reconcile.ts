// Good: both sides sorted, then walked together once.
// One line of the bank's file.
export type BankLine = { id: string; reference: string; amount_cents: number };

// An invoice still waiting for its payment. The number is unique.
export type OpenInvoice = { id: number; number: string; amount_cents: number };

export type Match = { lineId: string; invoiceId: number | null };

export function matchPayments(lines: BankLine[], invoices: OpenInvoice[]): Match[] {
  const order = lines.map((line, at) => ({ at, reference: line.reference })).sort((a, b) => compare(a.reference, b.reference));
  const sorted = [...invoices].sort((a, b) => compare(a.number, b.number));
  const matches: Match[] = new Array(lines.length);
  let next = 0;
  for (const { at, reference } of order) {
    while (next < sorted.length && compare(sorted[next].number, reference) < 0) next += 1;
    const invoice = sorted[next];
    const paid = invoice !== undefined && invoice.number === reference && invoice.amount_cents === lines[at].amount_cents;
    matches[at] = { lineId: lines[at].id, invoiceId: paid ? invoice.id : null };
  }
  return matches;
}

function compare(a: string, b: string): number {
  return a < b ? -1 : a > b ? 1 : 0;
}
