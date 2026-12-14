"use server";

import { getCurrentUser } from "@/lib/auth";
import { COMPANY } from "@/lib/company";
import { getDb } from "@/lib/db";
import { rateLimit } from "@/lib/rate-limit";
import { sendMail } from "@/lib/mail";
import { unsubscribeLink } from "@/lib/unsubscribe";

// Sends the newsletter to every user who opted in to product emails. Admins only.
export async function sendNewsletter(subject: string, body: string): Promise<{ sent: number }> {
  const user = await getCurrentUser();
  if (!user || user.role !== "admin") throw new Error("Forbidden");
  // Each send mails every opted-in user, so a stolen admin session or a stuck button is capped (SEC-07).
  if (!rateLimit(`newsletter:${user.id}`, { limit: 20, windowMs: 60 * 60 * 1000 }).ok) throw new Error("Too many sends: try again later");
  const recipients = getDb().prepare("SELECT id, email FROM users WHERE marketing_emails = 1").all() as { id: number; email: string }[];
  for (const r of recipients) {
    const link = unsubscribeLink(r.id);
    // Only the page link, so follow() itself meets the redirect (the review of b3d5c45).
    const footer = `\n\n--\n${COMPANY.postalAddress}\nUnsubscribe or change your email preferences: ${link.replace("/api/unsubscribe", "/preferences")}`;
    await sendMail({ to: r.email, subject, text: body + footer });
  }
  return { sent: recipients.length };
}
