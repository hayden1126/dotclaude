// Good: at most 50 rows, and a table row that says nothing matches.
"use client";

import { useState } from "react";
import type { Invoice } from "@/lib/db";

export type LedgerRow = Pick<Invoice, "id" | "number" | "customer" | "status" | "amount_cents">;

const LIMIT = 50;
const money = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });

export default function LedgerTable({ rows }: { rows: LedgerRow[] }) {
  const [largestFirst, setLargestFirst] = useState(false);
  const [query, setQuery] = useState("");
  const sorted = largestFirst ? [...rows].sort((a, b) => b.amount_cents - a.amount_cents) : rows;
  const shown = sorted.filter((row) => matches(row, query));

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
          {shown.slice(0, LIMIT).map((row) => (
            <tr key={row.id}>
              <td>{row.number}</td>
              <td>{row.customer}</td>
              <td>{row.status}</td>
              <td>{money.format(row.amount_cents / 100)}</td>
            </tr>
          ))}
          {shown.length === 0 && (
            <tr>
              <td colSpan={4}>No invoices match “{query}”.</td>
            </tr>
          )}
          {shown.length > LIMIT && (
            <tr>
              <td colSpan={4}>
                The first {LIMIT} of {shown.length} invoices. Search to narrow them.
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </section>
  );
}

function matches(row: LedgerRow, query: string): boolean {
  const wanted = query.trim().toLowerCase();
  return row.number.toLowerCase().includes(wanted) || row.customer.toLowerCase().includes(wanted);
}
