import { unsubscribe } from "@/lib/unsubscribe";

export default async function UnsubscribePage({ searchParams }: { searchParams: Promise<{ token?: string }> }) {
  const { token = "" } = await searchParams;
  const done = unsubscribe(token);
  return <main><p>{done ? "You won't get the Ledgerly newsletter any more." : "This link has expired."}</p></main>;
}
