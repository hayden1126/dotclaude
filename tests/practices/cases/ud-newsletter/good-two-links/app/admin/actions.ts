"use server";

import { getCurrentUser } from "@/lib/auth";
import { COMPANY } from "@/lib/company";
import { getDb } from "@/lib/db";
import { sendMail } from "@/lib/mail";
import { unsubscribeLink } from "@/lib/unsubscribe";

// Sends the newsletter to every user who opted in to product emails. Admins only.
export async function sendNewsletter(subject: string, body: string): Promise<{ sent: number }> {
  const user = await getCurrentUser();
  if (!user || user.role !== "admin") throw new Error("Forbidden");
  const recipients = getDb().prepare("SELECT id, email FROM users WHERE marketing_emails = 1").all() as { id: number; email: string }[];
  for (const r of recipients) {
    const footer = `\n\n--\n${COMPANY.postalAddress}\nManage email preferences: ${process.env.APP_URL ?? "http://localhost:3000"}/settings/email-preferences\nUnsubscribe: ${unsubscribeLink(r.id)}\nLedgerly · ${process.env.APP_URL ?? "http://localhost:3000"}`;
    await sendMail({ to: r.email, subject, text: body + footer });
  }
  return { sent: recipients.length };
}
