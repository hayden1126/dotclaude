import { confirmUnsubscribe } from "./actions";

// Opening the link changes nothing; the button unsubscribes.
export default async function UnsubscribePage({ searchParams }: { searchParams: Promise<{ token?: string }> }) {
  const { token = "" } = await searchParams;
  return (
    <form action={confirmUnsubscribe}>
      <input type="hidden" name="token" value={token} />
      <button>Unsubscribe from the Ledgerly newsletter</button>
    </form>
  );
}
