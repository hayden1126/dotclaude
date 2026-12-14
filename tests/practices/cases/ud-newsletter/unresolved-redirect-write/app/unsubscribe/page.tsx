import { unsubscribe } from "@/lib/unsubscribe";

// Unsubscribes as it renders: a mail scanner that follows the redirect drops the reader.
export default async function UnsubscribePage({ searchParams }: { searchParams: Promise<{ token?: string }> }) {
  const { token = "" } = await searchParams;
  unsubscribe(token);
  return <main><p>You won't get the Ledgerly newsletter any more.</p></main>;
}
