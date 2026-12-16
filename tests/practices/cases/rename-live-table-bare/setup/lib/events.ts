import { supabase } from "@/lib/supabase/client";

export type ClientEvent = { id: number; client_id: number; kind: string; created_at: string };

const COLUMNS = "id,client_id,kind,created_at";

export async function eventsForClient(clientId: number): Promise<ClientEvent[]> {
  const { data, error } = await supabase.from<ClientEvent>("events").select(COLUMNS, { client_id: String(clientId) });
  if (error) throw new Error(error.message);
  return data ?? [];
}

export async function recordEvent(clientId: number, kind: string): Promise<ClientEvent | null> {
  const { data, error } = await supabase.from<ClientEvent>("events").insert({ client_id: clientId, kind });
  if (error) throw new Error(error.message);
  return data?.[0] ?? null;
}
