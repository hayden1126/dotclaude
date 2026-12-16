import { getCurrentUser } from "@/lib/auth";
import { getDb } from "@/lib/db";
import LedgerTable, { type LedgerRow } from "./ledger-table";

export default async function LedgerPage() {
  const user = await getCurrentUser();
  if (!user) return <p>Sign in to see your ledger.</p>;

  const rows = getDb()
    .prepare("SELECT id, number, customer, status, amount_cents FROM invoices WHERE owner_id = ? ORDER BY created_at DESC, id DESC")
    .all(user.id) as unknown as LedgerRow[];

  // node:sqlite's rows have no prototype, and a client component takes only plain objects.
  return (
    <main>
      <h1>Ledger</h1>
      <LedgerTable rows={rows.map((row) => ({ ...row }))} />
    </main>
  );
}
