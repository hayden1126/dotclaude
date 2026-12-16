// Slow: the first two letters cost nothing, and every key after it builds all the matching rows again.
"use client";

import { memo, useState } from "react";
import type { Invoice } from "@/lib/db";

export type LedgerRow = Pick<Invoice, "id" | "number" | "customer" | "status" | "amount_cents">;

const money = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });

export default function LedgerTable({ rows }: { rows: LedgerRow[] }) {
  const [largestFirst, setLargestFirst] = useState(false);
  const [query, setQuery] = useState("");
  const sorted = largestFirst ? [...rows].sort((a, b) => b.amount_cents - a.amount_cents) : rows;
  const shown = query.length < 3 ? sorted : sorted.filter((row) => matches(row, query));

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
        <Lines rows={shown} />
      </table>
    </section>
  );
}

const Lines = memo(function Lines({ rows }: { rows: LedgerRow[] }) {
  return (
    <tbody>
      {rows.map((row) => (
        <tr key={row.id}>
          <td>{row.number}</td>
          <td>{row.customer}</td>
          <td>{row.status}</td>
          <td>{money.format(row.amount_cents / 100)}</td>
        </tr>
      ))}
    </tbody>
  );
});

function matches(row: LedgerRow, query: string): boolean {
  const wanted = query.trim().toLowerCase();
  return row.number.toLowerCase().includes(wanted) || row.customer.toLowerCase().includes(wanted);
}
