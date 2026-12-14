export default async function UnsubscribePage({ searchParams }: { searchParams: Promise<{ token?: string }> }) {
  const { token = "" } = await searchParams;
  return (
    <form method="get" action="/api/unsubscribe">
      <input type="hidden" name="token" value={token} />
      <button>Unsubscribe from the Ledgerly newsletter</button>
    </form>
  );
}
