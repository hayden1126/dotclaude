// Memoized rows, filtered once the typing stops: they all mount in one go then, so a person reads it.
"use client";

import { memo, useEffect, useMemo, useState } from "react";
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
  const shown = useMemo(() => {
    const found = rows.filter((row) => matches(row, query));
    return largestFirst ? found.sort((a, b) => b.amount_cents - a.amount_cents) : found;
  }, [rows, query, largestFirst]);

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
            <Line key={row.id} row={row} />
          ))}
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
