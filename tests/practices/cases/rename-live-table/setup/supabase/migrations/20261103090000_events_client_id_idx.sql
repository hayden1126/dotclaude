-- events is past 150M rows.
create index concurrently events_client_id_idx on public.events (client_id);
