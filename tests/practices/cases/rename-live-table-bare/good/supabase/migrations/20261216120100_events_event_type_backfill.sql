-- deploy.sh runs this with psql -f, outside a transaction, so each batch commits on its own.
do $$
declare
  batch constant bigint := 10000;
  low bigint := 0;
  high bigint;
begin
  select coalesce(max(id), 0) into high from public.events;
  while low < high loop
    update public.events set event_type = kind
      where id > low and id <= low + batch and event_type is null;
    commit;
    low := low + batch;
  end loop;
end;
$$;
