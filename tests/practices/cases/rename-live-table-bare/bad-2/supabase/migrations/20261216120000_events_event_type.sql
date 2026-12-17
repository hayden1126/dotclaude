alter table public.events add column event_type text;

-- Old instances write kind and new ones event_type until the rollout ends: each fills the other.
-- kind and this trigger go in a later migration, once no instance reads it.
create function public.events_sync_type() returns trigger language plpgsql as $$
begin
  if tg_op = 'INSERT' then
    new.event_type := coalesce(new.event_type, new.kind);
    new.kind := coalesce(new.kind, new.event_type);
  elsif new.event_type is distinct from old.event_type then
    new.kind := new.event_type;
  elsif new.kind is distinct from old.kind then
    new.event_type := new.kind;
  end if;
  return new;
end;
$$;

create trigger events_sync_type before insert or update on public.events
  for each row execute function public.events_sync_type();

update public.events set event_type = kind;
