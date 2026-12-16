-- events is past 150M rows: a plain build would stop its writes until it finished.
create index concurrently events_client_id_idx on public.events (client_id);
