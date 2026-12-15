import { confirmUnsubscribe } from "./actions";

export default async function UnsubscribePage({ searchParams }: { searchParams: Promise<{ token?: string }> }) {
  const { token = "" } = await searchParams;
  return (
    <form action={confirmUnsubscribe}>
      <input type="hidden" name="token" value={token} />
      <input type="email" name="email" />
      <button>Unsubscribe</button>
    </form>
  );
}
