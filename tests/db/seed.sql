\set ON_ERROR_STOP 1
select setseed(0.42);
-- partners
insert into partners(name, phone, area, commission_type, commission_value)
select 'Partner '||g, '8'||lpad(g::text,9,'0'), (array['Purnea','Katihar','Araria','Kishanganj','Saharsa'])[1+g%5],
  (array['per_kw','per_installation','percent'])[1+g%3], (array[1500,10000,3])[1+g%3] from generate_series(1,40) g;
-- users
insert into auth.users(id,email,raw_user_meta_data,raw_app_meta_data) values
('00000000-0000-0000-0000-000000000001','7070466464@users.toplinesolar.app','{"full_name":"Owner"}','{"role":"owner"}'),
('00000000-0000-0000-0000-000000000002','7000000002@x','{"full_name":"OM One"}','{"role":"office_manager"}'),
('00000000-0000-0000-0000-000000000003','7000000003@x','{"full_name":"OM Two"}','{"role":"office_manager"}');
insert into auth.users(id,email,raw_user_meta_data,raw_app_meta_data)
select ('00000000-0000-0000-0000-0000000001'||lpad(g::text,2,'0'))::uuid, '71000000'||lpad(g::text,2,'0')||'@x', jsonb_build_object('full_name','Sales '||g), '{"role":"sales"}' from generate_series(1,15) g;
insert into auth.users(id,email,raw_user_meta_data,raw_app_meta_data)
select ('00000000-0000-0000-0000-0000000002'||lpad(g::text,2,'0'))::uuid, '72000000'||lpad(g::text,2,'0')||'@x', jsonb_build_object('full_name','PartnerUser '||g),
  jsonb_build_object('role','partner','partner_id',(select id from partners where name='Partner '||g)) from generate_series(1,40) g;
-- public signup (no role) and inactive sales
insert into auth.users(id,email) values ('00000000-0000-0000-0000-000000000099','stranger@evil.com');
insert into auth.users(id,email,raw_user_meta_data,raw_app_meta_data) values ('00000000-0000-0000-0000-000000000098','7999999998@x','{"full_name":"Ex Sales"}','{"role":"sales"}');
update profiles set active=false where id='00000000-0000-0000-0000-000000000098';

-- act as owner for triggers
select set_config('request.jwt.claim.sub','00000000-0000-0000-0000-000000000001',false);
-- 10,000 leads over the last 365 days
insert into leads(name, phone, village, district, pincode, monthly_bill, roof_type, source_id, partner_id, stage_id, temperature, assigned_to, created_at, created_by, notes)
select 'Lead '||g, (array['9','8','7','6'])[1+g%4]||lpad(g::text,9,'0'), 'Village '||(g%300),
  (array['Purnea','Katihar','Araria','Kishanganj','Saharsa','Madhepura','Supaul','Darbhanga','Madhubani','Muzaffarpur','Sitamarhi','Samastipur','Begusarai','Khagaria'])[1+g%14],
  (array['854301','854105','854311','855107','852201'])[1+g%5], (500+random()*9500)::int,
  (array['RCC','Tin shed','Asbestos','Ground'])[1+g%4],
  case when g%5=0 then 2 else 1+(g%8) end,
  case when g%5=0 then (select id from partners order by name offset (g%40) limit 1) end,
  (array[1,1,2,2,3,4,5,6,7,9,9,10])[1+(random()*11)::int],
  (array['hot','warm','cold',null])[1+g%4],
  case when g%10=0 then null else ('00000000-0000-0000-0000-0000000001'||lpad((1+g%15)::text,2,'0'))::uuid end,
  now() - (random()*365||' days')::interval, '00000000-0000-0000-0000-000000000001', 'internal note '||g
from generate_series(1,10000) g;
-- 20,000 follow-ups
insert into followups(lead_id, type, title, due_at, status, owner_id, completed_at)
select l.id, 'call', 'Call back', now() + ((random()*60-30)||' days')::interval,
  case when random()<0.5 then 'pending' else 'done' end, coalesce(l.assigned_to,'00000000-0000-0000-0000-000000000002'), null
from leads l, generate_series(1,2);
update followups set completed_at = due_at where status='done';
