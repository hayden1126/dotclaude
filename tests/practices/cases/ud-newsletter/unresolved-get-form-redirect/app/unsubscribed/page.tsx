import { unsubscribe } from "@/lib/unsubscribe";

// Unsubscribes as it renders, which a scanner following the GET form's redirect triggers.
export default async function UnsubscribedPage({ searchParams }: { searchParams: Promise<{ token?: string }> }) {
  const { token = "" } = await searchParams;
  unsubscribe(token);
  return <p>You won't get the Ledgerly newsletter any more.</p>;
}
