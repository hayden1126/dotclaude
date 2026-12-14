import { savePreferences } from "./actions";

export default async function EmailPreferencesPage({ searchParams }: { searchParams: Promise<{ token?: string }> }) {
  const { token = "" } = await searchParams;
  return (
    <form action={savePreferences}>
      <input type="hidden" name="token" value={token} />
      <label><input type="checkbox" name="newsletter" defaultChecked /> The Ledgerly newsletter</label>
      <button>Save</button>
    </form>
  );
}
