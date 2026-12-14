-- Fixes for the five serious bugs from the end-to-end test report (2026-11-17).
-- 1. Quotes list froze for sales: the visibility rule scanned every project for each quote.
-- 2. Lists over 1,000 rows were cut off: the server lists below get a stable order so the
--    app can fetch them page by page (the paging itself is in the app).
-- 3. Partners could look up any customer's name and salesperson with the duplicate-phone check.
-- 4. The office manager could add up all customer payments and project values (owner's choice:
--    restrict). They now see payments they recorded, and one project's money at a time on its
--    own page; project values no longer come back in any list.
-- 5. A sent quotation could be switched back to Draft and changed.

-- ---------- 1. Quotation visibility without the per-row project scan ----------
create index if not exists projects_lead_idx on public.projects(lead_id);

drop policy quotations_select on public.quotations;
drop policy quotations_update on public.quotations;
-- (select ...) makes Postgres work each helper out once per query instead of once per row.
create policy quotations_select on public.quotations for select to authenticated using (
  (deleted_at is null or (select public.is_owner())) and (
    (select public.is_staff_admin())
    or ((select public.my_role()) = 'sales' and (
      exists (select 1 from public.leads l where l.id = quotations.lead_id and l.deleted_at is null
              and (l.assigned_to = (select auth.uid()) or l.created_by = (select auth.uid())))
      or exists (select 1 from public.projects p where p.id = quotations.project_id and p.deleted_at is null
              and (p.assigned_to = (select auth.uid()) or p.created_by = (select auth.uid())))
      or exists (select 1 from public.projects p where p.lead_id = quotations.lead_id and p.deleted_at is null
              and (p.assigned_to = (select auth.uid()) or p.created_by = (select auth.uid())))))));
create policy quotations_update on public.quotations for update to authenticated using (
  (deleted_at is null or (select public.is_owner())) and (
    (select public.is_staff_admin())
    or ((select public.my_role()) = 'sales' and (
      exists (select 1 from public.leads l where l.id = quotations.lead_id and l.deleted_at is null
              and (l.assigned_to = (select auth.uid()) or l.created_by = (select auth.uid())))
      or exists (select 1 from public.projects p where p.id = quotations.project_id and p.deleted_at is null
              and (p.assigned_to = (select auth.uid()) or p.created_by = (select auth.uid())))
      or exists (select 1 from public.projects p where p.lead_id = quotations.lead_id and p.deleted_at is null
              and (p.assigned_to = (select auth.uid()) or p.created_by = (select auth.uid()))))))) with check (true);

-- Same rule for revisions and quotation files.
create or replace function public.can_see_quote(q uuid) returns boolean
language sql stable security definer set search_path = public as $$
  select exists (select 1 from public.quotations x where x.id = q and (x.deleted_at is null or public.is_owner()) and (
    public.is_staff_admin()
    or (public.my_role() = 'sales' and (
      exists (select 1 from public.leads l where l.id = x.lead_id and l.deleted_at is null and (l.assigned_to = auth.uid() or l.created_by = auth.uid()))
      or exists (select 1 from public.projects p where p.id = x.project_id and p.deleted_at is null and (p.assigned_to = auth.uid() or p.created_by = auth.uid()))
      or exists (select 1 from public.projects p where p.lead_id = x.lead_id and p.deleted_at is null and (p.assigned_to = auth.uid() or p.created_by = auth.uid()))))))
$$;

-- ---------- 3. Duplicate-phone check tells partners only that the number exists ----------
create or replace function public.find_lead_by_phone(p text)
returns table(id uuid, lead_no text, name text, assigned_name text, visible boolean)
language sql stable security definer set search_path = public as $$
  select case when public.my_role() = 'partner' then null else l.id end,
         case when public.my_role() = 'partner' then null else l.lead_no end,
         case when public.my_role() = 'partner' then null else l.name end,
         case when public.my_role() = 'partner' then null else pr.full_name end,
         (public.is_staff_admin() or l.assigned_to = auth.uid() or l.created_by = auth.uid())
  from public.leads l left join public.profiles pr on pr.id = l.assigned_to
  where l.deleted_at is null and (l.phone = p or l.whatsapp = p or l.alt_phone = p)
    and public.my_role() is not null
  limit 1
$$;

-- ---------- 4. Office manager: no bulk view of payments or project values ----------
-- Payments list: the office manager reads only the entries they recorded.
drop policy transactions_select on public.transactions;
drop policy transactions_update on public.transactions;
create policy transactions_select on public.transactions for select to authenticated using (
  (deleted_at is null or (select public.is_owner())) and (
    (select public.is_owner())
    or ((select public.my_role()) = 'office_manager' and created_by = (select auth.uid()))
    or ((select public.my_role()) = 'partner' and kind = 'commission' and partner_id = (select public.my_partner_id()))));
create policy transactions_update on public.transactions for update to authenticated using (
  (deleted_at is null or (select public.is_owner())) and (
    (select public.is_owner())
    or ((select public.my_role()) = 'office_manager' and created_by = (select auth.uid())))) with check (true);

-- One project's money entries, for its own page and the customer's payment statement.
-- Owner: every entry. Office manager: customer payments plus the entries they recorded.
create or replace function public.project_txns(p uuid) returns setof public.transactions
language sql stable security definer set search_path = public as $$
  select t.* from public.transactions t
  where t.project_id = p and t.deleted_at is null and (
    public.is_owner()
    or (public.my_role() = 'office_manager' and public.can_see_project(p) and (t.direction = 'in' or t.created_by = auth.uid())))
  order by t.txn_date desc, t.created_at desc, t.id
$$;

-- Project value: hidden from every list. Read one project at a time through project_value().
revoke select on public.projects from authenticated, anon;
grant select (id, project_no, customer_id, lead_id, capacity_kw, system_type, customer_type, finance_type, status_id,
  status_changed_at, assigned_to, installer_names, start_date, installed_on, completed_on, panel_brand, panel_wattage,
  panel_count, inverter_brand, inverter_capacity_kw, inverter_serial, panel_serials, structure_type, battery_details,
  locked, notes, created_by, created_at, updated_at, deleted_at) on public.projects to authenticated;
-- NOTE: a column added to projects later must be added to the grant above (except money columns).

create or replace function public.project_value(p uuid) returns numeric
language sql stable security definer set search_path = public as $$
  select pr.total_cost from public.projects pr where pr.id = p and (public.is_owner() or public.can_see_project(p))
$$;

-- Dues: the office manager sees what is still due, not each project's value or what was received.
create or replace function public.dues_list()
returns table (project_id uuid, project_no text, customer_name text, phone text, village text, status text, total_cost numeric,
               received numeric, pending numeric, last_payment date, start_date date, locked boolean)
language sql stable security definer set search_path = public as $$
  select p.id, p.project_no, c.name, c.phone, c.village, s.name,
         case when public.is_owner() then p.total_cost end,
         case when public.is_owner() then coalesce(t.rec, 0) end,
         greatest(coalesce(p.total_cost, 0) - coalesce(t.rec, 0), 0), t.lastp, p.start_date, p.locked
  from public.projects p
  join public.customers c on c.id = p.customer_id
  join public.project_statuses s on s.id = p.status_id
  left join lateral (select sum(amount) rec, max(txn_date) lastp from public.transactions x
                     where x.project_id = p.id and x.direction = 'in' and x.deleted_at is null) t on true
  where public.is_staff_admin() and p.deleted_at is null and not s.is_cancelled
    and coalesce(p.total_cost, 0) - coalesce(t.rec, 0) > 0
  order by coalesce(t.lastp, p.start_date, p.created_at::date), p.id
$$;

-- Commission list: stable order so the app can page through it.
create or replace function public.commission_list()
returns table (id uuid, partner_id uuid, partner_name text, project_id uuid, project_no text, customer_name text, capacity_kw numeric,
               amount numeric, basis text, earned_at timestamptz, paid numeric, pending numeric)
language sql stable security definer set search_path = public as $$
  select cm.id, cm.partner_id, pa.name, cm.project_id, p.project_no, c.name, p.capacity_kw, cm.amount, cm.basis, cm.earned_at,
         coalesce(t.paid, 0), greatest(cm.amount - coalesce(t.paid, 0), 0)
  from public.commissions cm
  join public.partners pa on pa.id = cm.partner_id
  join public.projects p on p.id = cm.project_id
  join public.customers c on c.id = p.customer_id
  left join lateral (select sum(amount) paid from public.transactions x where x.kind = 'commission' and x.project_id = cm.project_id
                     and x.partner_id = cm.partner_id and x.deleted_at is null) t on true
  where public.is_staff_admin() or (public.my_role() = 'partner' and cm.partner_id = public.my_partner_id())
  order by cm.earned_at desc, cm.id
$$;

-- ---------- 5. A sent quotation can't go back to Draft ----------
create or replace function public.quotations_no_redraft() returns trigger
language plpgsql set search_path = public as $$
begin
  if old.status <> 'Draft' and new.status = 'Draft' then
    raise exception 'This quotation has been sent, so it can''t go back to Draft. Make a revision (new version) to change it.';
  end if;
  return new;
end $$;
drop trigger if exists quotations_no_redraft on public.quotations;
create trigger quotations_no_redraft before update of status on public.quotations
  for each row execute function public.quotations_no_redraft();

-- ---------- Permissions for new and changed functions ----------
revoke execute on function public.project_txns(uuid), public.project_value(uuid), public.quotations_no_redraft() from public, anon;
grant execute on function public.project_txns(uuid), public.project_value(uuid) to authenticated;
revoke execute on function public.find_lead_by_phone(text), public.can_see_quote(uuid), public.dues_list(), public.commission_list() from public, anon;
grant execute on function public.find_lead_by_phone(text), public.can_see_quote(uuid), public.dues_list(), public.commission_list() to authenticated;
