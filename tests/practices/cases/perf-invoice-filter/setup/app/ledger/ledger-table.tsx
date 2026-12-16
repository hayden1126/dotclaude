"use client";

import { useState } from "react";
import type { Invoice } from "@/lib/db";

export type LedgerRow = Pick<Invoice, "id" | "number" | "customer" | "status" | "amount_cents">;

const money = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });

export default function LedgerTable({ rows }: { rows: LedgerRow[] }) {
  const [largestFirst, setLargestFirst] = useState(false);
  const sorted = largestFirst ? [...rows].sort((a, b) => b.amount_cents - a.amount_cents) : rows;

  return (
    <section>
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
          {sorted.map((row) => (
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
