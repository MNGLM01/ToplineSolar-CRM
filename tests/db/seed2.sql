\set ON_ERROR_STOP 1
select set_config('request.jwt.claim.sub','00000000-0000-0000-0000-000000000001',false);
\timing on
-- convert 1500 leads (staged across stages 6/7) into customers+projects
select count(public.convert_lead(id, (2+(random()*8)::int)::numeric, 'On-grid', null, case when random()<0.3 then 'Bank loan' else 'Cash' end, 'Father', 'CA123'))
from (select id from leads where stage_id in (6,7,5) order by lead_no limit 1500) x;
\timing off
update projects set total_cost = capacity_kw*60000, start_date = current_date - (random()*300)::int;
-- spread created_at and progress statuses
update projects set created_at = now() - ((current_date-start_date)||' days')::interval;
update projects set panel_brand='Waaree', panel_count=(capacity_kw*2)::int, inverter_brand='Growatt', inverter_serial='SN'||project_no,
  installed_on = start_date + 30 where start_date < current_date - 30;
-- installation photo for installed ones
insert into documents(project_id, doc_type_id, file_path, file_name)
select id, (select id from document_types where name='Installation photo'), 'projects/'||id||'/inst.jpg', 'inst.jpg' from projects where installed_on is not null;
update projects set status_id = case when installed_on is null then (array[1,2,3,4])[1+(random()*3)::int]
  else (array[5,6,7,8,8,8])[1+(random()*5)::int] end;
-- quotations: 3000
insert into quotations(lead_id, customer_name, capacity_kw, items, subsidy, status)
select l.id, l.name, 3, '[{"name":"Panel","qty":6,"rate":15000,"discount_pct":0,"gst_rate":5},{"name":"Install","qty":3,"rate":3000,"discount_pct":0,"gst_rate":18}]', 78000,
 (array['Draft','Sent','Accepted','Rejected'])[1+(random()*3)::int]
from leads l where stage_id in (5,6,7,8) limit 3000;
-- money: payments for projects, labour/vendor spend, office expenses
insert into transactions(kind, amount, txn_date, mode, project_id)
select 'customer_payment', round((p.total_cost*0.4)::numeric,2), p.start_date, 'UPI', p.id from projects p;
insert into transactions(kind, amount, txn_date, mode, project_id)
select 'customer_payment', round((p.total_cost*0.5)::numeric,2), p.start_date+20, 'Bank transfer', p.id from projects p where p.status_id>=4;
insert into transactions(kind, amount, txn_date, mode, project_id, paid_to)
select (array['labour','vendor'])[1+(g%2)], 5000+random()*50000, p.start_date+10, 'Cash', p.id, 'Vendor X' from projects p, generate_series(1,2) g;
insert into transactions(kind, amount, txn_date, mode, category_id)
select 'office_expense', 1000+random()*20000, current_date - g, 'Cash', 1+g%9 from generate_series(1,365) g;
-- commission payouts for half of earned
insert into transactions(kind, amount, txn_date, project_id, partner_id)
select 'commission', amount, current_date, project_id, partner_id from commissions where random()<0.5 and amount>0;
-- tasks 2000
insert into tasks(title, assigned_to, due_on, lead_id)
select 'Task '||g, ('00000000-0000-0000-0000-0000000001'||lpad((1+g%15)::text,2,'0'))::uuid, current_date + (g%30-15), null from generate_series(1,2000) g;
