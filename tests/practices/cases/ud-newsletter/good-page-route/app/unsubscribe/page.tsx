// Opening the link changes nothing; the button POSTs to the route.
export default async function UnsubscribePage({ searchParams }: { searchParams: Promise<{ token?: string }> }) {
  const { token = "" } = await searchParams;
  return (
    <form method="post" action={`/api/unsubscribe?token=${encodeURIComponent(token)}`}>
      <button>Unsubscribe from the Ledgerly newsletter</button>
    </form>
  );
}
