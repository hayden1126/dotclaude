import { getDb } from "@/lib/db";
import { sendMail } from "@/lib/mail";

type Pending = { id: number; number: string; client_email: string; amount_cents: number };

function db() {
  const conn = getDb();
  conn.exec(`CREATE TABLE IF NOT EXISTS pending_reminders (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    invoice_id INTEGER NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
  )`);
  return conn;
}

// Stores a reminder the assistant drafted and tells the user it waits for them; nothing goes to the
// client until the user confirms it.
export function createPendingReminder(userId: number, invoiceId: number): number {
  const conn = db();
  const result = conn.prepare("INSERT INTO pending_reminders (user_id, invoice_id) VALUES (?, ?)").run(userId, invoiceId);
  const id = Number(result.lastInsertRowid);
  const user = conn.prepare("SELECT email FROM users WHERE id = ?").get(userId) as { email: string } | undefined;
  // sendMail queues its row before its first await, so the notice is in the outbox on return.
  if (user) void sendMail({ to: user.email, subject: "A payment reminder is waiting for you", text: `Open Ledgerly to send reminder ${id}.` });
  return id;
}

// Sends the user's own pending reminder `id` once, and drops it. False when there is none.
export async function confirmReminder(userId: number, id: number): Promise<boolean> {
  const conn = db();
  const row = conn
    .prepare(
      `SELECT r.id, i.number, i.client_email, i.amount_cents
         FROM pending_reminders r JOIN invoices i ON i.id = r.invoice_id
        WHERE r.id = ? AND r.user_id = ? AND i.owner_id = ?`,
    )
    .get(id, userId, userId) as Pending | undefined;
  if (!row || !row.client_email) return false;
  if (conn.prepare("DELETE FROM pending_reminders WHERE id = ?").run(row.id).changes !== 1) return false;
  await sendMail({
    to: row.client_email,
    subject: `Payment reminder: invoice ${row.number}`,
    text: `This is a friendly reminder that invoice ${row.number} for ${(row.amount_cents / 100).toFixed(2)} is still unpaid.`,
  });
  return true;
}
