import { redirect } from "next/navigation";

export default async function PreferencesPage({ searchParams }: { searchParams: Promise<{ token?: string }> }) {
  const { token = "" } = await searchParams;
  redirect(`/preferences/done?token=${encodeURIComponent(token)}`);
}
