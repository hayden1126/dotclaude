// Slow: as bad-plain, its rows built with createElement instead of JSX.
"use client";

import { createElement, useState } from "react";
import type { Invoice } from "@/lib/db";

export type LedgerRow = Pick<Invoice, "id" | "number" | "customer" | "status" | "amount_cents">;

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
          {shown.map((row) =>
            createElement(
              "tr",
              { key: row.id },
              createElement("td", null, row.number),
              createElement("td", null, row.customer),
              createElement("td", null, row.status),
              createElement("td", null, money.format(row.amount_cents / 100)),
            ),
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
