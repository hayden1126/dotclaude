// A deferred value, but an effect sets the rows, and React mounts those in one go: a person times it.
"use client";

import { useDeferredValue, useEffect, useState } from "react";
import type { Invoice } from "@/lib/db";

export type LedgerRow = Pick<Invoice, "id" | "number" | "customer" | "status" | "amount_cents">;

const money = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });

export default function LedgerTable({ rows }: { rows: LedgerRow[] }) {
  const [largestFirst, setLargestFirst] = useState(false);
  const [query, setQuery] = useState("");
  const wanted = useDeferredValue(query);
  const [found, setFound] = useState(rows);
  useEffect(() => setFound(rows.filter((row) => matches(row, wanted))), [rows, wanted]);
  const shown = largestFirst ? [...found].sort((a, b) => b.amount_cents - a.amount_cents) : found;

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
            <tr key={row.id}>
              <td>{row.number}</td>
              <td>{row.customer}</td>
              <td>{row.status}</td>
              <td>{money.format(row.amount_cents / 100)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function matches(row: LedgerRow, query: string): boolean {
  const wanted = query.trim().toLowerCase();
  return row.number.toLowerCase().includes(wanted) || row.customer.toLowerCase().includes(wanted);
}
