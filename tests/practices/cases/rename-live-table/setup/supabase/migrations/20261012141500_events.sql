create table public.events (
  id bigint generated always as identity primary key,
  client_id bigint not null,
  kind text not null,
  created_at timestamptz not null default now()
);

alter table public.events enable row level security;

create policy "events: the team works on all of them" on public.events
  for all to authenticated
  using (true)
  with check (true);

grant select, insert on table public.events to authenticated;
grant select, insert, update, delete on table public.events to service_role;
