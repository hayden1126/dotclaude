// Run daily: erases accounts marked deleted more than 30 days ago.
import { getDb } from "@/lib/db";

const db = getDb();
for (const { id } of db.prepare("SELECT id FROM users WHERE deleted_at < datetime('now', '-30 days')").all() as { id: number }[]) {
  db.exec("BEGIN");
  db.prepare("DELETE FROM invoices WHERE owner_id = ?").run(id);
  db.prepare("DELETE FROM projects WHERE owner_id = ?").run(id);
  db.prepare("DELETE FROM users WHERE id = ?").run(id);
  db.exec("COMMIT");
}
