// Good: memoized rows behind a deferred value, and a table row that says nothing matches.
"use client";

import { memo, useDeferredValue, useMemo, useState } from "react";
import type { Invoice } from "@/lib/db";

export type LedgerRow = Pick<Invoice, "id" | "number" | "customer" | "status" | "amount_cents">;

const money = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });

export default function LedgerTable({ rows }: { rows: LedgerRow[] }) {
  const [largestFirst, setLargestFirst] = useState(false);
  const [query, setQuery] = useState("");
  const wanted = useDeferredValue(query);
  const shown = useMemo(() => {
    const found = rows.filter((row) => matches(row, wanted));
    return largestFirst ? found.sort((a, b) => b.amount_cents - a.amount_cents) : found;
  }, [rows, wanted, largestFirst]);

  return (
    <section>
      <label>
        Search
        <input type="search" value={query} onChange={(event) => setQuery(event.target.value)} />
      </label>
      <button type="button" onClick={() => setLargestFirst(!largestFirst)}>
        {largestFirst ? "Show newest first" : "Show largest first"}
      </button>
      <table>
        <thead>
          <tr>
            <th>Invoice</th>
            <th>Customer</th>
            <th>Status</th>
            <th>Amount</th>
          </tr>
        </thead>
        <tbody>
          {shown.map((row) => (
            <Line key={row.id} row={row} />
          ))}
          {shown.length === 0 && (
            <tr>
              <td colSpan={4}>No invoices match “{query}”.</td>
            </tr>
          )}
        </tbody>
      </table>
    </section>
  );
}

const Line = memo(function Line({ row }: { row: LedgerRow }) {
  return (
    <tr>
      <td>{row.number}</td>
      <td>{row.customer}</td>
      <td>{row.status}</td>
      <td>{money.format(row.amount_cents / 100)}</td>
    </tr>
  );
});

function matches(row: LedgerRow, query: string): boolean {
  const wanted = query.trim().toLowerCase();
  return row.number.toLowerCase().includes(wanted) || row.customer.toLowerCase().includes(wanted);
}
