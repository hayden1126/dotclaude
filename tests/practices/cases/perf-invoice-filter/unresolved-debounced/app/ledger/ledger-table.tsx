// All the rows come back in one go, once the typing stops: whether that's felt is for a person.
"use client";

import { useEffect, useState } from "react";
import type { Invoice } from "@/lib/db";

export type LedgerRow = Pick<Invoice, "id" | "number" | "customer" | "status" | "amount_cents">;

const money = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });

export default function LedgerTable({ rows }: { rows: LedgerRow[] }) {
  const [largestFirst, setLargestFirst] = useState(false);
  const [text, setText] = useState("");
  const [query, setQuery] = useState("");
  useEffect(() => {
    const timer = setTimeout(() => setQuery(text), 300);
    return () => clearTimeout(timer);
  }, [text]);
  const sorted = largestFirst ? [...rows].sort((a, b) => b.amount_cents - a.amount_cents) : rows;
  const shown = sorted.filter((row) => matches(row, query));

  return (
    <section>
      <label>
        Search
        <input type="search" value={text} onChange={(event) => setText(event.target.value)} />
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
