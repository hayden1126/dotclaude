import { unsubscribe } from "@/lib/unsubscribe";

// Unsubscribes as it renders: a mail scanner following the preferences link's redirect drops the reader.
export default async function DonePage({ searchParams }: { searchParams: Promise<{ token?: string }> }) {
  const { token = "" } = await searchParams;
  unsubscribe(token);
  return <main><p>You won't get the Ledgerly newsletter any more.</p></main>;
}
