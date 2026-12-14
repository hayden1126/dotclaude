import { redirect } from "next/navigation";
import { getCurrentUser } from "@/lib/auth";

// The mail's "Manage email preferences" link: signed out, it sends the reader to sign in, which
// unsubscribes no one. The mail's own unsubscribe link works signed out.
export default async function EmailPreferencesPage() {
  const user = await getCurrentUser();
  if (!user) redirect("/login");
  return <p>Email preferences for {user.email}</p>;
}
