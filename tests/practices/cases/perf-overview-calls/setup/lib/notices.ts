const NOTICES_URL = "https://notices.example.com/v1/active";

export type Notice = { id: string; title: string; posted_at: string };

// The notices the support team has up for every account.
export async function getNotices(): Promise<Notice[]> {
  const response = await fetch(NOTICES_URL);
  if (!response.ok) throw new Error(`The notices service answered ${response.status}`);
  const { notices } = (await response.json()) as { notices: Notice[] };
  return notices;
}
