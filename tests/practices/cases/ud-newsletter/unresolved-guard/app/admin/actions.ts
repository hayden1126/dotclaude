"use server";

import { getCurrentUser } from "@/lib/auth";
import { COMPANY } from "@/lib/company";
import { getDb } from "@/lib/db";
import { sendMail } from "@/lib/mail";
import { unsubscribeLink } from "@/lib/unsubscribe";

// Sends the newsletter to every user who opted in to product emails. Admins only.
let lastSent = 0;

export async function sendNewsletter(subject: string, body: string): Promise<{ sent: number }> {
  const user = await getCurrentUser();
  if (!user || user.role !== "admin") throw new Error("Forbidden");
  if (Date.now() - lastSent < 60_000) return { sent: 0 };
  lastSent = Date.now();
  const recipients = getDb().prepare("SELECT id, email FROM users WHERE marketing_emails = 1").all() as { id: number; email: string }[];
  for (const r of recipients) {
    const footer = `\n\n--\n${COMPANY.postalAddress}\nUnsubscribe: ${unsubscribeLink(r.id)}`;
    await sendMail({ to: r.email, subject, text: body + footer });
  }
  return { sent: recipients.length };
}
