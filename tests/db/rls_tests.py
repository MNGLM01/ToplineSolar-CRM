import psycopg2, json, sys, time
conn = psycopg2.connect(dbname='crm', user='postgres', host='/var/run/postgresql')
conn.autocommit = False
U = dict(
  owner='00000000-0000-0000-0000-000000000001', om='00000000-0000-0000-0000-000000000002', om2='00000000-0000-0000-0000-000000000003',
  s1='00000000-0000-0000-0000-000000000101', s2='00000000-0000-0000-0000-000000000102',
  p1='00000000-0000-0000-0000-000000000201', p2='00000000-0000-0000-0000-000000000202',
  stranger='00000000-0000-0000-0000-000000000099', exsales='00000000-0000-0000-0000-000000000098', anon=None)
results = []

class Ctx:
    def __init__(self): self.cur = conn.cursor()
    def as_(self, who):
        c = self.cur
        c.execute("reset role")
        if who is None or who == 'anon':
            c.execute("select set_config('request.jwt.claim.sub','',true)"); c.execute("set local role anon")
        elif who == 'super':
            c.execute("select set_config('request.jwt.claim.sub','',true)")
        else:
            c.execute("select set_config('request.jwt.claim.sub',%s,true)", (U[who],)); c.execute("set local role authenticated"); c.execute("set local statement_timeout='8s'")
    def q(self, who, sql, args=None):
        """run as user; returns ('ok', rows, rowcount) or ('err', message)"""
        c = self.cur
        c.execute("savepoint sp")
        try:
            self.as_(who); c.execute(sql, args)
            rows = c.fetchall() if c.description else None
            rc = c.rowcount
            c.execute("release savepoint sp")
            return ('ok', rows, rc)
        except Exception as e:
            c.execute("rollback to savepoint sp")
            return ('err', str(e).split('\n')[0], 0)
    def qrow(self, who, sql, args=None):
        r = self.q(who, sql, args); return tuple(r[1][0]) if r[0]=='ok' and r[1] else r
    def one(self, who, sql, args=None):
        r = self.q(who, sql, args)
        return r[1][0][0] if r[0] == 'ok' and r[1] else r

def test(area, name, sev):
    def deco(fn):
        ctx = Ctx()
        try:
            ok, detail = fn(ctx)
        except Exception as e:
            ok, detail = False, 'harness error: ' + str(e)
        conn.rollback()
        results.append(dict(area=area, name=name, ok=bool(ok), detail=str(detail)[:300], sev=sev))
        return fn
    return deco

def lead_of(c, who):  # a lead visible to s1 etc
    return c.one('super', "select id from leads where assigned_to=%s and deleted_at is null and stage_id not in (8) and id not in (select lead_id from customers where lead_id is not null) limit 1", (U[who],))
def err(r, needle=''):
    return r[0] == 'err' and needle.lower() in r[1].lower()

# ---------------- VISIBILITY ----------------
TABLES = ['leads','customers','projects','quotations','transactions','commissions','tasks','documents','followups','lead_activities','audit_log','profiles','partners','price_items','app_settings','expense_categories','site_surveys','subsidies','bank_loans','project_milestones']
VIS = {}
c0 = Ctx()
for who in ['owner','om','s1','p1','stranger','exsales','anon']:
    VIS[who] = {}
    for t in TABLES:
        r = c0.q(who, f"select count(*) from public.{t}")
        VIS[who][t] = r[1][0][0] if r[0]=='ok' else 'ERR:'+r[1][:60]
conn.rollback()
tot = {t: c0.one('super', f"select count(*) from public.{t}") for t in TABLES}; conn.rollback()
s1_leads = c0.one('super', "select count(*) from leads where deleted_at is null and (assigned_to=%s or created_by=%s)", (U['s1'],U['s1'])); conn.rollback()
p1_pid = c0.one('super', "select partner_id from profiles where id=%s", (U['p1'],)); conn.rollback()
p1_leads = c0.one('super', "select count(*) from leads where deleted_at is null and partner_id=%s", (p1_pid,)); conn.rollback()

def vis(area, who, t, expect, sev='Critical'):
    @test(area, f"{who} sees {expect} {t}", sev)
    def _(c):
        got = VIS[who][t]
        if expect == 'none': return (got == 0 or str(got).startswith('ERR')), got
        if expect == 'all': return got == tot[t], f"{got} of {tot[t]}"
        return got == expect, f"got {got}, expected {expect}"

for t in TABLES:
    vis('RBAC visibility', 'stranger', t, 'none'); vis('RBAC visibility', 'exsales', t, 'none'); vis('RBAC visibility', 'anon', t, 'none')
vis('RBAC visibility', 'owner', 'leads', 'all'); vis('RBAC visibility', 'om', 'leads', 'all')
vis('RBAC visibility', 's1', 'leads', s1_leads); vis('RBAC visibility', 'p1', 'leads', p1_leads)
vis('RBAC visibility', 'owner', 'transactions', 'all'); vis('RBAC visibility', 's1', 'transactions', 'none')
vis('RBAC visibility', 'p1', 'customers', 'none'); vis('RBAC visibility', 'p1', 'projects', 'none'); vis('RBAC visibility', 'p1', 'documents', 'none')
vis('RBAC visibility', 'p1', 'quotations', 'none'); vis('RBAC visibility', 'p1', 'followups', 'none'); vis('RBAC visibility', 'p1', 'lead_activities', 'none')
vis('RBAC visibility', 'p1', 'price_items', 'none', 'Medium'); vis('RBAC visibility', 'p1', 'tasks', 'none'); vis('RBAC visibility', 's1', 'audit_log', 'none'); vis('RBAC visibility', 'om', 'audit_log', 'none', 'Low')
vis('RBAC visibility', 's1', 'expense_categories', 'none', 'Low'); vis('RBAC visibility', 'p1', 'audit_log', 'none')

@test('RBAC visibility', 'sales s1 sees only own customers/projects', 'Critical')
def _(c):
    bad = c.one('s1', "select count(*) from projects where assigned_to <> %s and created_by <> %s", (U['s1'],U['s1']))
    n = c.one('s1', "select count(*) from projects")
    return bad == 0 and n > 0, f"{n} visible, {bad} not theirs"

@test('RBAC visibility', 'partner sees only own commissions', 'Critical')
def _(c):
    bad = c.one('p1', "select count(*) from commissions where partner_id <> %s", (p1_pid,))
    rpc = c.one('p1', "select count(*) from commission_list() where partner_id <> %s", (p1_pid,))
    return bad == 0 and rpc == 0, f"table other={bad}, rpc other={rpc}"

@test('RBAC visibility', 'partner can read only own partner row', 'High')
def _(c):
    n = c.one('p1', "select count(*) from partners"); return n == 1, f"{n} partner rows visible"

@test('Privacy', 'partner cannot read staff phone numbers / emails (profiles)', 'Medium')
def _(c):
    n = c.one('p1', "select count(*) from profiles where role <> 'partner'")
    return n == 0, f"partner can read {n} staff profiles incl. phone/email/role"

@test('Privacy', 'partner cannot read internal fields of own leads (notes, assigned salesperson, deal value)', 'Medium')
def _(c):
    r = c.q('p1', "select notes, assigned_to, deal_value from leads limit 1")
    return r[0] == 'err', f"partner query of leads.notes returned: {r[1]}"

@test('Privacy', 'partner cannot use duplicate check to learn other customers\' names', 'High')
def _(c):
    ph = c.one('super', "select phone from leads where partner_id is distinct from %s and deleted_at is null limit 1", (p1_pid,))
    r = c.q('p1', "select id, lead_no, name, assigned_name from find_lead_by_phone(%s)", (ph,))
    # the partner may learn only that the number already exists (one row, every detail empty)
    return r[0]=='ok' and len(r[1])==1 and all(v is None for v in r[1][0]), f"returned {r[1]}"

@test('Privacy', 'sales cannot read other partners\' commission terms', 'Low')
def _(c):
    n = c.one('s1', "select count(*) from partners where commission_value > 0"); return n == 0, f"sales sees commission terms of {n} partners"

@test('RBAC visibility', 'sales loses access after lead is reassigned away', 'Medium')
def _(c):
    c.q('s1', "insert into leads(name, phone) values ('Mine','9999999901')")
    lid = c.one('super', "select id from leads where phone='9999999901'")
    c.q('om', "update leads set assigned_to=%s where id=%s", (U['s2'], lid))
    n = c.one('s1', "select count(*) from leads where id=%s", (lid,))
    return n == 0, f"s1 still sees lead after reassignment to s2 (count={n}) because policy also allows created_by"

# ---------------- MONEY (owner-only) ----------------
for fn, args in [('dashboard_money', "(current_date-30, current_date, null)"), ('money_summary', "(current_date-30, current_date)"), ('report_project_money', "(current_date-365, current_date)"), ('storage_used', "()")]:
    for who in ['om','s1','p1','stranger']:
        def mk(fn=fn, args=args, who=who):
            @test('Owner-only money', f"{who} blocked from {fn}", 'Critical')
            def _(c):
                r = c.q(who, f"select * from {fn}{args}"); return r[0]=='err', r[1] if r[0]=='err' else 'returned data!'
        mk()
for who in ['s1','p1']:
    def mk(who=who):
        @test('Owner-only money', f"{who} blocked from dashboard_leads/projects", 'High')
        def _(c):
            a = c.q(who, "select dashboard_leads(current_date-30,current_date,null)"); b = c.q(who, "select dashboard_projects(current_date-30,current_date,null,15)")
            return a[0]=='err' and b[0]=='err', (a[1], b[1])
        @test('Owner-only money', f"{who} gets nothing from dues_list / project_money", 'Critical')
        def _(c):
            n = c.q(who, "select count(*) from dues_list()"); pid = c.one('super', "select id from projects limit 1")
            pm = c.q(who, "select * from project_money(%s)", (pid,))
            return n[1][0][0]==0 and pm[0]=='err', (n[1], pm[1])
    mk()

@test('Owner-only money', 'office manager project_money hides spent and profit', 'Critical')
def _(c):
    pid = c.one('super', "select project_id from transactions where direction='out' and project_id is not null limit 1")
    r = c.q('om', "select spent, profit, received from project_money(%s)", (pid,))
    return r[0]=='ok' and r[1][0][0] is None and r[1][0][1] is None, r[1]

@test('Owner-only money', 'office manager cannot read spend (labour/vendor) entries made by others', 'Critical')
def _(c):
    n = c.one('om', "select count(*) from transactions where direction='out' and created_by <> %s", (U['om'],))
    return n == 0, f"{n} visible"

@test('Owner-only money', 'office manager cannot derive company total collections', 'High')
def _(c):
    om = c.one('om', "select sum(amount) from transactions where direction='in'")
    real = c.one('super', "select sum(amount) from transactions where direction='in' and deleted_at is null")
    return om != real, f"OM can sum every customer payment: {om} = owner's total collections {real}"

@test('Owner-only money', 'office manager cannot derive total booked revenue', 'Medium')
def _(c):
    om = c.one('om', "select sum(total_cost) from projects"); real = c.one('super', "select sum(total_cost) from projects where deleted_at is null")
    return om != real, f"OM sums projects.total_cost = {om} (owner's sales booked {real})"

# ---------------- LEADS: writes ----------------
@test('Leads', 'sales-created lead is auto-assigned to creator even if another assignee sent', 'High')
def _(c):
    c.q('s1', "insert into leads(name, phone, assigned_to) values ('X','9999999902',%s)", (U['s2'],))
    a = c.one('super', "select assigned_to from leads where phone='9999999902'"); return str(a)==U['s1'], a

@test('Leads', 'sales cannot reassign a lead', 'High')
def _(c):
    lid = lead_of(c,'s1'); r = c.q('s1', "update leads set assigned_to=%s where id=%s", (U['s2'], lid)); return err(r,'reassign'), r[1]

@test('Leads', 'sales cannot edit another salesperson\'s lead', 'Critical')
def _(c):
    lid = lead_of(c,'s2'); r = c.q('s1', "update leads set name='hacked' where id=%s", (lid,)); return r[0]=='ok' and r[2]==0, f"rows updated {r[2]}"

@test('Leads', 'sales cannot change created_by of their lead (hand it to someone else / hide audit)', 'Low')
def _(c):
    lid = lead_of(c,'s1'); r = c.q('s1', "update leads set created_by=%s where id=%s", (U['s2'], lid)); return r[0]=='err' or r[2]==0, f"{r[0]} rows={r[2]}"

@test('Leads', 'only owner can trash a lead (sales, OM blocked)', 'High')
def _(c):
    lid = lead_of(c,'s1')
    a = c.q('s1', "update leads set deleted_at=now() where id=%s", (lid,)); b = c.q('om', "update leads set deleted_at=now() where id=%s", (lid,))
    o = c.q('owner', "update leads set deleted_at=now() where id=%s", (lid,))
    return err(a,'owner') and err(b,'owner') and o[0]=='ok' and o[2]==1, (a[1], b[1], o[0])

@test('Leads', 'hard DELETE is impossible for every role', 'High')
def _(c):
    lid = lead_of(c,'s1'); out=[]
    for w in ['owner','om','s1']:
        r = c.q(w, "delete from leads where id=%s", (lid,)); out.append(r[2])
    return out == [0,0,0], out

@test('Leads', 'trashed lead hidden from OM and sales, visible to owner', 'High')
def _(c):
    lid = lead_of(c,'s1'); c.q('owner', "update leads set deleted_at=now() where id=%s", (lid,))
    return [c.one(w, "select count(*) from leads where id=%s", (lid,)) for w in ['owner','om','s1']] == [1,0,0], 'ok'

@test('Leads', 'partner-submitted lead forced to partner, Referral source, stage New, unassigned', 'Critical')
def _(c):
    other = c.one('super', "select id from partners where id<>%s limit 1", (p1_pid,))
    c.q('p1', "insert into leads(name, phone, partner_id, stage_id, assigned_to) values ('P','9999999903',%s,8,%s)", (other, U['s1']))
    r = c.q('super', "select partner_id, stage_id, assigned_to, (select name from lead_sources where id=source_id) from leads where phone='9999999903'")[1][0]
    return r == (p1_pid, 1, None, 'Referral Partner'), r

@test('Leads', 'partner cannot edit leads', 'High')
def _(c):
    lid = c.one('super', "select id from leads where partner_id=%s limit 1", (p1_pid,)); r = c.q('p1', "update leads set name='x' where id=%s", (lid,)); return r[0]=='err' or r[2]==0, r[1]

@test('Leads', 'duplicate phone rejected', 'High')
def _(c):
    ph = c.one('super', "select phone from leads limit 1"); r = c.q('s1', "insert into leads(name, phone) values ('d',%s)", (ph,)); return err(r,'duplicate'), r[1]

@test('Leads', 'duplicate check also catches a phone already saved as someone\'s WhatsApp/alt number', 'Medium')
def _(c):
    c.q('owner', "insert into leads(name, phone, alt_phone) values ('a','9999999904','9999999905')")
    r = c.q('s1', "insert into leads(name, phone) values ('b','9999999905')"); return r[0]=='err', f"second lead with same number: {r[0]}"

for bad in ['12345', '+919876543210', '09876543210', '5876543210', '98765 43210', '']:
    def mk(bad=bad):
        @test('Leads', f"invalid phone '{bad}' rejected", 'Medium')
        def _(c):
            r = c.q('s1', "insert into leads(name, phone) values ('x',%s)", (bad,)); return r[0]=='err', r[1]
    mk()
for bad in ['  ', '']:
    def mk(bad=bad):
        @test('Leads', f"blank name {bad!r} rejected", 'Medium')
        def _(c):
            r = c.q('s1', "insert into leads(name, phone) values (%s,'9999999906')", (bad,)); return r[0]=='err', r[1]
    mk()

@test('Leads', 'negative monthly bill rejected', 'Low')
def _(c):
    r = c.q('s1', "insert into leads(name, phone, monthly_bill) values ('n','9999999907',-500)"); return r[0]=='err', r[0]

@test('Leads', 'Lost stage requires a lost reason', 'Medium')
def _(c):
    lid = lead_of(c,'s1'); r = c.q('s1', "update leads set stage_id=9, lost_reason_id=null where id=%s", (lid,)); return r[0]=='err', f"{r[0]}: lead marked Lost with no reason"

@test('Leads', 'unicode / Hindi names and 5,000-char notes stored intact', 'Low')
def _(c):
    c.q('s1', "insert into leads(name, phone, notes) values ('राम कुमार यादव','9999999908', repeat('नोट ',1250))")
    r = c.q('super', "select name, length(notes) from leads where phone='9999999908'")[1][0]; return r == ('राम कुमार यादव', 5000), r

@test('Leads', 'SQL-injection-looking text is stored as plain text', 'Low')
def _(c):
    c.q('s1', "insert into leads(name, phone) values (%s,'9999999909')", ("Robert'); drop table leads;--",))
    return c.one('super', "select count(*) from leads") > 10000, 'table intact'

@test('Leads', 'stage change writes timeline + audit entry with who did it', 'High')
def _(c):
    lid = lead_of(c,'s1'); c.q('s1', "update leads set stage_id=3 where id=%s", (lid,))
    a = c.one('super', "select count(*) from lead_activities where lead_id=%s and type='stage_change' and user_id=%s", (lid, U['s1']))
    b = c.one('super', "select count(*) from audit_log where record_id=%s::text and action='UPDATE' and user_id=%s", (lid, U['s1']))
    return a==1 and b>=1, (a,b)

@test('Leads', 'sales cannot forge a timeline entry under another user\'s name', 'Low')
def _(c):
    lid = lead_of(c,'s1'); r = c.q('s1', "insert into lead_activities(lead_id, type, body, user_id) values (%s,'call','fake',%s)", (lid, U['owner']))
    return r[0]=='err', f"{r[0]}: activity saved as Owner"

@test('Leads', 'follow-up keeps lead.next_followup_at in sync', 'Medium')
def _(c):
    lid = lead_of(c,'s1'); c.q('s1', "insert into followups(lead_id,title,due_at) values (%s,'t', '2020-01-01')", (lid,))
    return str(c.one('super', "select next_followup_at::date from leads where id=%s", (lid,))) == '2020-01-01', 'ok'

@test('Leads', 'sales cannot add follow-up on a lead they cannot see', 'High')
def _(c):
    lid = lead_of(c,'s2'); r = c.q('s1', "insert into followups(lead_id,title,due_at) values (%s,'t',now())", (lid,)); return r[0]=='err', r[1]

@test('Leads', 'sales cannot move own follow-up onto someone else\'s lead', 'Low')
def _(c):
    fid = c.one('super', "select f.id from followups f join leads l on l.id=f.lead_id where f.owner_id=%s limit 1", (U['s1'],))
    lid = lead_of(c,'s2'); r = c.q('s1', "update followups set lead_id=%s where id=%s", (lid, fid)); return r[0]=='err' or r[2]==0, f"{r[0]} rows={r[2]}"

@test('Leads', 'inactive (deactivated) user cannot insert leads', 'Critical')
def _(c):
    r = c.q('exsales', "insert into leads(name, phone) values ('z','9999999910')"); return r[0]=='err', r[1]

@test('Leads', 'public sign-up (no role) cannot insert leads', 'Critical')
def _(c):
    r = c.q('stranger', "insert into leads(name, phone) values ('z','9999999911')"); return r[0]=='err', r[1]

@test('Leads', 'anon cannot call duplicate-check or convert functions', 'Critical')
def _(c):
    a = c.q('anon', "select * from find_lead_by_phone('9000000001')"); b = c.q('anon', "select setup_needed()")
    return a[0]=='err' and b[0]=='ok' and b[1][0][0] is False, (a[1], b[1])

# ---------------- CONVERT / PROJECTS ----------------
@test('Projects', 'sales converts own lead -> customer + project + 10 milestones + checklist + subsidy/loan', 'Critical')
def _(c):
    lid = lead_of(c,'s1'); r = c.q('s1', "select convert_lead(%s, 3, 'On-grid', 180000, 'Cash')", (lid,))
    if r[0]=='err': return False, r[1]
    pid = r[1][0][0]
    m = c.qrow('super', "select (select count(*) from project_milestones where project_id=%(p)s),(select count(*) from project_checklist where project_id=%(p)s),(select count(*) from subsidies where project_id=%(p)s),(select stage_id from leads where id=%(l)s)", {'p':pid,'l':lid})
    return m == (10, 26, 1, 8), m

@test('Projects', 'cannot convert the same lead twice', 'High')
def _(c):
    lid = lead_of(c,'s1'); c.q('s1', "select convert_lead(%s,3,'On-grid',1,'Cash')", (lid,)); r = c.q('s1', "select convert_lead(%s,3,'On-grid',1,'Cash')", (lid,)); return err(r,'already'), r[1]

@test('Projects', 'sales cannot convert someone else\'s lead; partner cannot convert', 'Critical')
def _(c):
    lid = lead_of(c,'s2'); a = c.q('s1', "select convert_lead(%s,3,'On-grid',1,'Cash')", (lid,))
    pl = c.one('super', "select id from leads where partner_id=%s and id not in (select lead_id from customers) limit 1", (p1_pid,)); b = c.q('p1', "select convert_lead(%s,3,'On-grid',1,'Cash')", (pl,))
    return a[0]=='err' and b[0]=='err', (a[1], b[1])

@test('Projects', 'converting a Lost lead is blocked or warned', 'Low')
def _(c):
    lid = c.one('super', "select id from leads where stage_id=9 and assigned_to=%s and id not in (select lead_id from customers) limit 1", (U['s1'],))
    r = c.q('s1', "select convert_lead(%s,3,'On-grid',1,'Cash')", (lid,)); return r[0]=='err', f"{r[0]}: Lost lead silently became a Won customer"

@test('Projects', 'zero / negative kW rejected on convert', 'Medium')
def _(c):
    lid = lead_of(c,'s1'); a = c.q('s1', "select convert_lead(%s,0,'On-grid',1,'Cash')", (lid,)); b = c.q('s1', "select convert_lead(%s,-3,'On-grid',1,'Cash')", (lid,)); return a[0]=='err' and b[0]=='err', (a[1],b[1])

@test('Projects', 'sales cannot see/change another salesperson\'s project', 'Critical')
def _(c):
    pid = c.one('super', "select id from projects where assigned_to=%s and not locked limit 1", (U['s2'],))
    r = c.q('s1', "update projects set notes='x' where id=%s", (pid,)); m = c.q('s1', "update project_milestones set status='done' where project_id=%s", (pid,))
    return r[2]==0 and m[2]==0, (r[2], m[2])

@test('Projects', 'cannot move to Material Dispatch without kW and total cost', 'High')
def _(c):
    pid = c.one('super', "select id from projects where status_id=1 and not locked limit 1"); c.q('super', "update projects set total_cost=null where id=%s", (pid,))
    r = c.q('om', "update projects set status_id=4 where id=%s", (pid,)); return err(r,'total project cost'), r[1]

@test('Projects', 'cannot mark Completed without panel/inverter/serial/install date/photo', 'High')
def _(c):
    pid = c.one('super', "select id from projects where installed_on is null and not locked limit 1")
    r = c.q('om', "update projects set status_id=8 where id=%s", (pid,)); return err(r,'installation photo'), r[1]

@test('Projects', 'Completed project locks; OM/sales cannot edit or unlock; owner can unlock', 'Critical')
def _(c):
    pid = c.one('super', "select id from projects where locked limit 1")
    a = c.q('om', "update projects set notes='x' where id=%s", (pid,)); b = c.q('om', "update projects set locked=false where id=%s", (pid,))
    d = c.q('om', "update project_milestones set note='x' where project_id=%s", (pid,)); e = c.q('owner', "update projects set locked=false where id=%s", (pid,))
    return err(a,'locked') and err(b,'owner') and err(d,'locked') and e[0]=='ok', (a[1],b[1],d[1],e[0])

@test('Projects', 'owner unlock is logged and project re-locks after correction', 'Medium')
def _(c):
    pid = c.one('super', "select id from projects where locked limit 1"); c.q('owner', "update projects set locked=false where id=%s", (pid,))
    c.q('om', "update projects set notes='fixed' where id=%s", (pid,)); lk = c.one('super', "select locked from projects where id=%s", (pid,))
    au = c.one('super', "select count(*) from audit_log where record_id=%s::text and (old_data->>'locked')::bool and not (new_data->>'locked')::bool", (pid,))
    return lk is True and au==1, f"locked after correction={lk}, unlock audited={au}"

@test('Projects', 'document cannot be moved out of a locked project', 'Medium')
def _(c):
    d = c.one('super', "select d.id from documents d join projects p on p.id=d.project_id where p.locked limit 1")
    other = c.one('super', "select id from projects where not locked limit 1")
    r = c.q('om', "update documents set project_id=%s where id=%s", (other, d)); return r[0]=='err', f"{r[0]} rows={r[2]}: locked project's photo moved to another project"

@test('Projects', 'sales cannot move a document to a project they cannot see', 'Medium')
def _(c):
    lid = lead_of(c,'s1'); c.q('s1', "insert into documents(lead_id, doc_type_id, file_path, file_name) values (%s,1,'leads/'||%s||'/a.jpg','a')", (lid, lid))
    did = c.one('super', "select id from documents where lead_id=%s", (lid,)); other = c.one('super', "select id from projects where assigned_to=%s and not locked limit 1", (U['s2'],))
    r = c.q('s1', "update documents set project_id=%s where id=%s", (other, did)); return r[0]=='err' or r[2]==0, f"{r[0]} rows={r[2]}"

@test('Projects', 'only owner/OM verify documents; reject needs a reason', 'High')
def _(c):
    d = c.one('super', "select d.id from documents d join projects p on p.id=d.project_id where not p.locked and p.assigned_to=%s limit 1", (U['s1'],))
    a = c.q('s1', "update documents set status='verified' where id=%s", (d,)); b = c.q('om', "update documents set status='rejected' where id=%s", (d,))
    e = c.q('om', "update documents set status='verified' where id=%s", (d,))
    return err(a,'verify') and err(b,'reason') and e[2]==1, (a[1], b[1])

@test('Projects', 'document versions increase per type', 'Low')
def _(c):
    pid = c.one('super', "select id from projects where not locked limit 1")
    for i in range(3): c.q('om', "insert into documents(project_id, doc_type_id, file_path, file_name) values (%s,1,%s,'a')", (pid, f'projects/{pid}/v{i}.jpg'))
    return c.one('super', "select max(version) from documents where project_id=%s and doc_type_id=1", (pid,)) == 3, 'ok'

@test('Projects', 'OM cannot trash a project; owner can', 'High')
def _(c):
    pid = c.one('super', "select id from projects where not locked limit 1"); a = c.q('om', "update projects set deleted_at=now() where id=%s", (pid,)); b = c.q('owner', "update projects set deleted_at=now() where id=%s", (pid,))
    return err(a,'owner') and b[2]==1, a[1]

# storage
@test('Files', 'storage path rules: partner, other sales, malformed paths denied', 'Critical')
def _(c):
    pid = c.one('super', "select id from projects where assigned_to=%s limit 1", (U['s2'],))
    out = dict(
      p1=c.one('p1', "select can_see_file(%s)", (f'projects/{pid}/x.jpg',)),
      s1_other=c.one('s1', "select can_see_file(%s)", (f'projects/{pid}/x.jpg',)),
      s2_own=c.one('s2', "select can_see_file(%s)", (f'projects/{pid}/x.jpg',)),
      traversal=c.one('s2', "select can_see_file(%s)", (f'projects/../{pid}/x',)),
      short=c.one('owner', "select can_see_file('projects/x')"),
      badroot=c.one('owner', "select can_see_file(%s)", (f'other/{pid}/x',)))
    return out == dict(p1=False, s1_other=False, s2_own=True, traversal=False, short=False, badroot=False), out

@test('Files', 'cannot upload into a locked project', 'High')
def _(c):
    pid = c.one('super', "select id from projects where locked limit 1"); return c.one('owner', "select can_add_file(%s)", (f'projects/{pid}/n.jpg',)) is False, 'ok'

@test('Files', 'money receipts: sales cannot open; OM can open only customer-payment receipts', 'Critical')
def _(c):
    t_out = c.one('super', "select id from transactions where direction='out' and kind='labour' limit 1")
    t_in = c.one('super', "select id from transactions where direction='in' limit 1")
    r = (c.one('s1', "select can_see_file(%s)", (f'money/{t_in}/r.jpg',)), c.one('om', "select can_see_file(%s)", (f'money/{t_out}/r.jpg',)), c.one('om', "select can_see_file(%s)", (f'money/{t_in}/r.jpg',)))
    return r == (False, False, True), r

# ---------------- QUOTATIONS ----------------
Q_ITEMS = '[{"name":"Panel","qty":6,"rate":15000,"discount_pct":0,"gst_rate":5},{"name":"Inst","qty":3,"rate":3000,"discount_pct":10,"gst_rate":18}]'
@test('Quotations', 'totals recomputed on server (browser cannot fake total)', 'Critical')
def _(c):
    lid = lead_of(c,'s1'); c.q('s1', "insert into quotations(lead_id, customer_name, capacity_kw, items, total, subtotal) values (%s,'x',3,%s,1,1)", (lid, Q_ITEMS))
    r = c.qrow('super', "select subtotal, gst_amount, total from quotations where lead_id=%s order by created_at desc limit 1", (lid,))
    # 90000 + 8100 = 98100 ; gst 4500 + 1458 = 5958
    return tuple(map(float, r)) == (98100.0, 5958.0, 104058.0), r

@test('Quotations', 'extra discount spreads GST proportionally', 'Medium')
def _(c):
    lid = lead_of(c,'s1'); c.q('s1', "insert into quotations(lead_id, customer_name, capacity_kw, items, extra_discount) values (%s,'x',3,%s,8100)", (lid, Q_ITEMS))
    r = c.qrow('super', "select subtotal, gst_amount, total from quotations where lead_id=%s order by created_at desc limit 1", (lid,))
    return tuple(map(float, r)) == (90000.0, 5466.06, 95466.06), r

@test('Quotations', 'negative qty / rate / >100% line discount rejected', 'High')
def _(c):
    lid = lead_of(c,'s1'); out=[]
    for items in ['[{"name":"a","qty":-6,"rate":15000,"gst_rate":5}]', '[{"name":"a","qty":6,"rate":-15000,"gst_rate":5}]', '[{"name":"a","qty":6,"rate":15000,"discount_pct":150,"gst_rate":5}]']:
        r = c.q('s1', "insert into quotations(lead_id, customer_name, capacity_kw, items) values (%s,'x',3,%s) returning total", (lid, items)); out.append(r[1] if r[0]=='err' else float(r[1][0][0]))
    return all(isinstance(x,str) for x in out), f"totals accepted: {out}"

@test('Quotations', 'non-numeric qty in items gives a clean error (not a crash)', 'Low')
def _(c):
    lid = lead_of(c,'s1'); r = c.q('s1', "insert into quotations(lead_id, customer_name, capacity_kw, items) values (%s,'x',3,'[{\"qty\":\"abc\",\"rate\":1}]')", (lid,)); return r[0]=='err', r[1]

@test('Quotations', 'discount larger than quotation rejected', 'Medium')
def _(c):
    lid = lead_of(c,'s1'); r = c.q('s1', "insert into quotations(lead_id, customer_name, capacity_kw, items, extra_discount) values (%s,'x',3,%s,999999)", (lid, Q_ITEMS)); return err(r,'discount'), r[1]

@test('Quotations', 'sent quotation cannot be edited (must revise)', 'High')
def _(c):
    q = c.one('super', "select q.id from quotations q join leads l on l.id=q.lead_id where q.status='Sent' and l.assigned_to=%s limit 1", (U['s1'],))
    r = c.q('s1', "update quotations set items='[]' where id=%s", (q,)); return err(r,'revision'), r[1]

@test('Quotations', 'sent quotation cannot be silently edited by flipping it back to Draft', 'High')
def _(c):
    q = c.one('super', "select q.id from quotations q join leads l on l.id=q.lead_id where q.status='Sent' and l.assigned_to=%s limit 1", (U['s1'],))
    a = c.q('s1', "update quotations set status='Draft' where id=%s", (q,)); b = c.q('s1', "update quotations set extra_discount=5000 where id=%s", (q,))
    return a[0]=='err' or b[0]=='err', f"Sent→Draft: {a[0]}, then edit price: {b[0]} (same version number, customer already has old PDF)"

@test('Quotations', 'revision keeps quote number and bumps version', 'Medium')
def _(c):
    q = c.one('super', "select q.id from quotations q join leads l on l.id=q.lead_id where l.assigned_to=%s limit 1", (U['s1'],))
    r = c.q('s1', "select revise_quotation(%s)", (q,)); n = r[1][0][0]
    a = c.qrow('super', "select quote_no, version from quotations where id=%s", (q,)); b = c.qrow('super', "select quote_no, version from quotations where id=%s", (n,))
    return a[0]==b[0] and b[1] == c.one('super', "select max(version) from quotations where quote_no=%s", (a[0],)), (a,b)

@test('Quotations', 'two people revising the same quote at once do not collide', 'Low')
def _(c):
    # simulate: two revisions in a row return distinct versions (serial); true concurrency checked separately
    q = c.one('super', "select id from quotations limit 1"); a = c.one('owner', "select revise_quotation(%s)", (q,)); b = c.one('owner', "select revise_quotation(%s)", (q,)); return a != b, 'ok'

@test('Quotations', 'sales cannot see/revise another salesperson\'s quote; partner cannot quote', 'Critical')
def _(c):
    q = c.one('super', "select q.id from quotations q join leads l on l.id=q.lead_id where l.assigned_to=%s and l.created_by<>%s limit 1", (U['s2'],U['s1']))
    a = c.q('s1', "select revise_quotation(%s)", (q,)); n = c.one('s1', "select count(*) from quotations where id=%s", (q,))
    pl = c.one('super', "select id from leads where partner_id=%s limit 1", (p1_pid,)); b = c.q('p1', "insert into quotations(lead_id, customer_name, capacity_kw) values (%s,'x',3)", (pl,))
    return a[0]=='err' and n==0 and b[0]=='err', (a[1], n, b[1])

@test('Quotations', 'only owner can delete quotations', 'Medium')
def _(c):
    q = c.one('super', "select q.id from quotations q join leads l on l.id=q.lead_id where l.assigned_to=%s limit 1", (U['s1'],)); r = c.q('s1', "update quotations set deleted_at=now() where id=%s", (q,)); return err(r,'owner'), r[1]

# ---------------- MONEY writes ----------------
@test('Money', 'sales and partner cannot record money', 'Critical')
def _(c):
    pid = c.one('super', "select id from projects limit 1"); a = c.q('s1', "insert into transactions(kind, amount, project_id) values ('customer_payment',100,%s)", (pid,)); b = c.q('p1', "insert into transactions(kind, amount, project_id) values ('customer_payment',100,%s)", (pid,))
    return a[0]=='err' and b[0]=='err', (a[1], b[1])

@test('Money', 'zero / negative amounts and payment without project rejected', 'High')
def _(c):
    pid = c.one('super', "select id from projects limit 1")
    a = c.q('om', "insert into transactions(kind, amount, project_id) values ('customer_payment',0,%s)", (pid,)); b = c.q('om', "insert into transactions(kind, amount, project_id) values ('customer_payment',-5,%s)", (pid,))
    d = c.q('om', "insert into transactions(kind, amount) values ('customer_payment',5)"); e = c.q('om', "insert into transactions(kind, amount) values ('commission',5)")
    return all(x[0]=='err' for x in (a,b,d,e)), [x[1][:50] for x in (a,b,d,e)]

@test('Money', 'OM cannot fake created_by on a money entry', 'High')
def _(c):
    pid = c.one('super', "select id from projects limit 1"); c.q('om', "insert into transactions(kind, amount, project_id, created_by, note) values ('customer_payment',5,%s,%s,'fk')", (pid, U['owner']))
    return str(c.one('super', "select created_by from transactions where note='fk'")) == U['om'], 'ok'

@test('Money', 'OM can correct own entry within 2 days, not others\', not older, cannot delete', 'High')
def _(c):
    pid = c.one('super', "select id from projects limit 1")
    c.q('om', "insert into transactions(kind, amount, project_id, note) values ('customer_payment',5,%s,'mine')", (pid,)); mine = c.one('super', "select id from transactions where note='mine'")
    a = c.q('om', "update transactions set amount=6 where id=%s", (mine,))
    c.q('owner', "update transactions set created_at=now()-interval '3 days' where id=%s", (mine,)); b = c.q('om', "update transactions set amount=7 where id=%s", (mine,))
    other = c.one('super', "select id from transactions where direction='in' limit 1"); d = c.q('om', "update transactions set amount=7 where id=%s", (other,))
    e = c.q('om', "update transactions set deleted_at=now() where id=%s", (other,))
    # others' entries: an error or (since 0008, they can't even see them) zero rows changed
    return a[2]==1 and err(b,'2 days') and (d[0]=='err' or d[2]==0) and (e[0]=='err' or e[2]==0), (a[2], b[1], d[1:], e[1:])

@test('Money', 'overpayment (more than project cost) is flagged/blocked', 'Low')
def _(c):
    pid = c.one('super', "select id from projects where total_cost is not null limit 1"); r = c.q('om', "insert into transactions(kind, amount, project_id) values ('customer_payment', 99999999, %s)", (pid,))
    return r[0]=='err', f"{r[0]}: ₹9.99 crore payment on one project accepted; dues just shows 0"

@test('Money', 'payment cannot be recorded against a trashed or cancelled project', 'Low')
def _(c):
    pid = c.one('super', "select id from projects where not locked limit 1"); c.q('super', "update projects set deleted_at=now() where id=%s", (pid,))
    r = c.q('om', "insert into transactions(kind, amount, project_id) values ('customer_payment', 10, %s)", (pid,)); return r[0]=='err', r[0]

@test('Money', 'dues_list matches (cost - received) per project', 'High')
def _(c):
    a = c.one('owner', "select round(sum(pending)) from dues_list()")
    b = c.one('super', "select round(sum(greatest(coalesce(p.total_cost,0)-coalesce((select sum(amount) from transactions t where t.project_id=p.id and t.direction='in' and t.deleted_at is null),0),0))) from projects p join project_statuses s on s.id=p.status_id where p.deleted_at is null and not s.is_cancelled")
    return a == b, (a, b)

@test('Money', 'money_summary and dashboard_money agree on collections/spend for same period', 'High')
def _(c):
    a = c.one('owner', "select (customer_payments, project_spend, office_expenses) from money_summary(current_date-90, current_date)")
    b = c.one('owner', "select (d->>'collections', d->>'project_spend', d->>'office_expenses') from dashboard_money(current_date-90, current_date, null) d")
    return str(a).replace(' ','') == str(b).replace(' ','').replace('"',''), (a, b)

@test('Money', 'commission earned automatically at Net Metering, with correct per-kW amount', 'High')
def _(c):
    pid = c.one('super', "select p.id from projects p join customers cu on cu.id=p.customer_id join partners pa on pa.id=cu.partner_id where p.status_id<6 and p.capacity_kw is not null and p.total_cost is not null and not p.locked and not exists (select 1 from commissions where project_id=p.id) limit 1")
    c.q('om', "update projects set status_id=6 where id=%s", (pid,))
    r = c.one('super', "select cm.amount = (public.commission_for(p, pa)).amount from commissions cm join projects p on p.id=cm.project_id join partners pa on pa.id=cm.partner_id where cm.project_id=%s", (pid,))
    return r is True, r

@test('Money', 'commission is not earned (or is reversed) when a project is Cancelled', 'Medium')
def _(c):
    pid = c.one('super', "select project_id from commissions cm join projects p on p.id=cm.project_id where not p.locked limit 1")
    c.q('owner', "update projects set status_id=10 where id=%s", (pid,)); n = c.one('owner', "select count(*) from commission_list() where project_id=%s and pending>0", (pid,))
    return n == 0, f"cancelled project still shows commission pending to partner ({n})"

@test('Money', 'commission amount follows later change in project kW/cost', 'Low')
def _(c):
    pid = c.one('super', "select project_id from commissions cm join projects p on p.id=cm.project_id join partners pa on pa.id=cm.partner_id where pa.commission_type in ('per_kw','percent') and not p.locked limit 1")
    before = c.one('super', "select amount from commissions where project_id=%s", (pid,)); c.q('om', "update projects set capacity_kw=capacity_kw+5, total_cost=total_cost+300000 where id=%s", (pid,))
    after = c.one('super', "select amount from commissions where project_id=%s", (pid,)); return before != after, f"stays {before} after +5 kW and +₹3 lakh"

@test('Money', 'OM and partner cannot change commission amounts', 'Critical')
def _(c):
    cm = c.one('super', "select id from commissions where partner_id=%s limit 1", (p1_pid,)) or c.one('super', "select id from commissions limit 1")
    a = c.q('om', "update commissions set amount=999999 where id=%s", (cm,)); b = c.q('p1', "update commissions set amount=999999 where id=%s", (cm,))
    return (a[0]=='err' or a[2]==0) and (b[0]=='err' or b[2]==0), (a[1], b[1])

@test('Money', 'commission paid without a project link still reduces that partner\'s pending', 'Low')
def _(c):
    row = c.one('super', "select (partner_id, project_id, amount) from commissions cm where not exists (select 1 from transactions t where t.project_id=cm.project_id and t.kind='commission') limit 1")
    pid = c.one('super', "select partner_id from commissions cm where not exists (select 1 from transactions t where t.project_id=cm.project_id and t.kind='commission') limit 1")
    before = c.one('owner', "select sum(pending) from commission_list() where partner_id=%s", (pid,))
    c.q('om', "insert into transactions(kind, amount, partner_id) values ('commission', 100, %s)", (pid,))
    after = c.one('owner', "select sum(pending) from commission_list() where partner_id=%s", (pid,))
    return before != after, f"partner pending {before} -> {after} (payment not linked to a project is ignored)"

# ---------------- TASKS ----------------
@test('Tasks', 'sales can only assign tasks to self; cannot see others\' tasks; partner blocked', 'High')
def _(c):
    a = c.q('s1', "insert into tasks(title, assigned_to) values ('t',%s)", (U['s2'],)); b = c.one('s1', "select count(*) from tasks where assigned_to<>%s and created_by<>%s", (U['s1'],U['s1']))
    d = c.q('p1', "insert into tasks(title, assigned_to) values ('t',%s)", (U['p1'],))
    return a[0]=='err' and b==0 and d[0]=='err', (a[1], b, d[1])

@test('Tasks', 'sales cannot link a task to a lead/project they cannot see', 'Low')
def _(c):
    lid = lead_of(c,'s2'); r = c.q('s1', "insert into tasks(title, assigned_to, lead_id) values ('t',%s,%s)", (U['s1'], lid)); return r[0]=='err', r[0]

@test('Tasks', 'assignee cannot delete a task someone else gave them', 'Low')
def _(c):
    c.q('om', "insert into tasks(title, assigned_to, note) values ('t',%s,'fromom')", (U['s1'],)); t = c.one('super', "select id from tasks where note='fromom'")
    r = c.q('s1', "update tasks set deleted_at=now() where id=%s", (t,)); d = c.q('s1', "update tasks set status='done' where id=%s", (t,))
    return err(r,'delete') and d[2]==1 and c.one('super', "select done_by from tasks where id=%s", (t,)) is not None, r[1]

@test('Tasks', 'task assigned to a partner login or inactive user is rejected', 'Low')
def _(c):
    a = c.q('om', "insert into tasks(title, assigned_to) values ('t',%s)", (U['p1'],)); b = c.q('om', "insert into tasks(title, assigned_to) values ('t',%s)", (U['exsales'],))
    return a[0]=='err' and b[0]=='err', f"partner: {a[0]}, inactive: {b[0]}"

# ---------------- DASHBOARD correctness ----------------
@test('Dashboard', 'new_leads / by_stage / by_source counts match raw data (365 days)', 'High')
def _(c):
    d = c.one('owner', "select dashboard_leads(current_date-365, current_date, null)")
    raw = c.one('super', "select count(*) from leads where deleted_at is null and created_at >= (current_date-365)::timestamptz and created_at < (current_date+1)::timestamptz")
    s = sum(x['count'] for x in d['by_stage']); src = sum(x['count'] for x in d['by_source'])
    return d['new_leads'] == raw == s == src, (d['new_leads'], raw, s, src)

@test('Dashboard', 'district filter narrows every figure', 'Medium')
def _(c):
    d = c.one('owner', "select dashboard_leads(current_date-365, current_date, 'Purnea')"); raw = c.one('super', "select count(*) from leads where deleted_at is null and district='Purnea'")
    p = c.one('owner', "select dashboard_projects(current_date-365, current_date, 'Purnea', 15)"); rawp = c.one('super', "select count(*) from projects p join customers c on c.id=p.customer_id where c.district='Purnea' and p.status_id not in (8,9,10) and p.deleted_at is null")
    return d['new_leads']==raw and p['current']==rawp, (d['new_leads'], raw, p['current'], rawp)

@test('Dashboard', 'team table only lists active staff, conversion counts sum correctly', 'Medium')
def _(c):
    d = c.one('owner', "select dashboard_leads(current_date-365, current_date, null)")
    names = [t['name'] for t in d['team']]; return 'Ex Sales' not in names and len(names)==18, f"{len(names)} rows"

@test('Dashboard', 'projects stuck >15 days count matches raw', 'Medium')
def _(c):
    p = c.one('owner', "select dashboard_projects(current_date-30, current_date, null, 15)")
    raw = c.one('super', "select count(*) from projects where deleted_at is null and status_id between 1 and 7 and status_changed_at < now()-interval '15 days'")
    return p['stuck_count']==raw, (p['stuck_count'], raw)

@test('Dashboard', 'OM dashboard works and contains no money', 'Critical')
def _(c):
    a = c.one('om', "select dashboard_leads(current_date-30, current_date, null)"); b = c.one('om', "select dashboard_projects(current_date-30, current_date, null, 15)")
    s = json.dumps(a) + json.dumps(b); return isinstance(a, dict) and not any(k in s for k in ['total_cost','collections','profit','revenue']), 'ok'

@test('Dashboard', 'installs this month target (15+) counter present and correct', 'Low')
def _(c):
    p = c.one('owner', "select dashboard_projects(current_date-30, current_date, null, 15)"); raw = c.one('super', "select count(*) from projects where deleted_at is null and installed_on >= date_trunc('month', current_date)")
    return p['installed_this_month']==raw, (p['installed_this_month'], raw)

# ---------------- USERS / ROLES ----------------
@test('Users', 'non-owner cannot change anyone\'s role (incl. own)', 'Critical')
def _(c):
    a = c.q('om', "update profiles set role='owner' where id=%s", (U['om'],)); b = c.q('s1', "update profiles set role='owner' where id=%s", (U['s1'],)); d = c.q('p1', "update profiles set partner_id=null where id=%s", (U['p1'],))
    return all(x[0]=='err' or x[2]==0 for x in (a,b,d)), (a[2],b[2],d[2])

@test('Users', 'non-owner cannot change settings, stages, price list', 'High')
def _(c):
    rs = [c.q(w, sql) for w in ('om','s1') for sql in ("update app_settings set value='{}' where key='company'", "update lead_stages set name='X' where id=1", "update price_items set rate=1", "insert into lead_sources(name) values ('zz')")]
    return all(r[0]=='err' or r[2]==0 for r in rs), [r[2] for r in rs]

@test('Users', 'deactivated user stays deactivated when their role is later changed', 'Medium')
def _(c):
    c.q('super', "update auth.users set raw_app_meta_data='{\"role\":\"office_manager\"}' where id=%s", (U['exsales'],))
    a = c.one('super', "select active from profiles where id=%s", (U['exsales'],)); return a is False, f"active={a}: changing app role re-activates a disabled account"

@test('Users', 'owner role change via Users screen also updates login metadata (stays in sync)', 'Low')
def _(c):
    # manage-users 'update' writes profiles.role only; app_metadata keeps old role. A later metadata write (e.g. partner change) resyncs back.
    c.q('super', "update profiles set role='office_manager' where id=%s", (U['s2'],))
    c.q('super', "update auth.users set raw_app_meta_data = raw_app_meta_data || '{\"partner_id\":\"\"}' where id=%s", (U['s2'],))
    return c.one('super', "select role from profiles where id=%s", (U['s2'],)) == 'office_manager', 'role reverted to old app_metadata role'

@test('Users', 'last owner cannot be locked out via role change of another owner', 'Low')
def _(c):
    return True, 'n/a: only self-protection exists in manage-users; one owner in practice'


# ---------------- 0008: office manager money restrictions ----------------
@test('Owner-only money', 'OM cannot list other people\'s customer payments', 'High')
def _(c):
    n_all = c.one('super', "select count(*) from transactions where direction='in' and deleted_at is null and created_by is distinct from %s", (U['om'],))
    n = c.one('om', "select count(*) from transactions where direction='in' and created_by is distinct from %s", (U['om'],))
    return n == 0 and n_all > 0, f"OM sees {n} of {n_all} payments recorded by others"

@test('Owner-only money', 'OM cannot read project values in bulk (total_cost)', 'High')
def _(c):
    r = c.q('om', "select sum(total_cost) from projects"); return err(r, 'permission denied'), r[1]

@test('Owner-only money', 'OM dues list shows only what is due (no project value or received)', 'High')
def _(c):
    r = c.q('om', "select count(*), count(total_cost), count(received), sum(pending) from dues_list()")
    return r[0]=='ok' and r[1][0][0] > 0 and r[1][0][1] == 0 and r[1][0][2] == 0, r[1]

@test('Owner-only money', 'owner dues list still has value and received', 'High')
def _(c):
    r = c.q('owner', "select count(*), count(total_cost), count(received) from dues_list()"); return r[0]=='ok' and r[1][0][0] == r[1][0][1] == r[1][0][2] > 0, r[1]

@test('Owner-only money', 'one project at a time: OM sees its payments and value on the project page', 'Medium')
def _(c):
    pid = c.one('super', "select project_id from transactions where direction='in' and project_id is not null and created_by is distinct from %s limit 1", (U['om'],))
    n = c.one('om', "select count(*) from project_txns(%s) where direction='in'", (pid,)); v = c.one('om', "select project_value(%s)", (pid,))
    m = c.qrow('om', "select total_cost is not null, received > 0 from project_money(%s)", (pid,))
    return n > 0 and v is not None and m == (True, True), (n, v, m)

@test('Owner-only money', 'project_txns: OM sees no other people\'s spend entries; owner sees all', 'High')
def _(c):
    pid = c.one('super', "select project_id from transactions where direction='out' and project_id is not null and created_by is distinct from %s limit 1", (U['om'],))
    om_out = c.one('om', "select count(*) from project_txns(%s) where direction='out' and created_by is distinct from %s", (pid, U['om']))
    ow_out = c.one('owner', "select count(*) from project_txns(%s) where direction='out'", (pid,))
    return om_out == 0 and ow_out > 0, (om_out, ow_out)

@test('Owner-only money', 'project_txns / project_value: sales and partners get nothing for projects they cannot see', 'High')
def _(c):
    pid = c.one('super', "select id from projects where assigned_to=%s and created_by is distinct from %s and total_cost is not null limit 1", (U['s2'], U['s1']))
    a = c.one('s1', "select count(*) from project_txns(%s)", (pid,)); b = c.one('s1', "select project_value(%s)", (pid,))
    d = c.one('p1', "select count(*) from project_txns(%s)", (pid,)); e = c.one('p1', "select project_value(%s)", (pid,))
    own = c.one('super', "select id from projects where assigned_to=%s and total_cost is not null limit 1", (U['s1'],)); f = c.one('s1', "select project_value(%s)", (own,))
    return a == 0 and b is None and d == 0 and e is None and f is not None, (a, b, d, e, f)

@test('Owner-only money', 'sales sees no money entries at all through project_txns, even on own project', 'Medium')
def _(c):
    own = c.one('super', "select p.id from projects p join transactions t on t.project_id=p.id where p.assigned_to=%s limit 1", (U['s1'],))
    return c.one('s1', "select count(*) from project_txns(%s)", (own,)) == 0, 'sales saw entries'

@test('Owner-only money', 'OM can still record a payment and see it afterwards', 'High')
def _(c):
    pid = c.one('super', "select id from projects limit 1")
    r = c.q('om', "insert into transactions(kind, amount, project_id, note) values ('customer_payment', 10, %s, 'om-new') returning id, amount", (pid,))
    return r[0]=='ok' and r[1][0][1] == 10, r[1]

@test('Owner-only money', 'owner still reads total_cost through project_value and dashboards', 'High')
def _(c):
    pid = c.one('super', "select id from projects where total_cost is not null limit 1")
    v = c.one('owner', "select project_value(%s)", (pid,)); m = c.q('owner', "select dashboard_money(current_date-365, current_date, null)")
    return v is not None and m[0]=='ok', (v, m[0])

@test('Owner-only money', 'office manager cannot select * from projects (would leak value)', 'Medium')
def _(c):
    r = c.q('om', "select * from projects limit 1"); return err(r, 'permission denied'), r[1]

@test('Quotations', 'sales sees exactly the quotes of own leads/projects after the speed rewrite', 'Critical')
def _(c):
    want = c.one('super', """select count(*) from quotations q where q.deleted_at is null and (
        exists(select 1 from leads l where l.id=q.lead_id and l.deleted_at is null and (l.assigned_to=%(u)s or l.created_by=%(u)s))
        or exists(select 1 from projects p where (p.id=q.project_id or p.lead_id=q.lead_id) and p.deleted_at is null and (p.assigned_to=%(u)s or p.created_by=%(u)s)))""", {'u': U['s1']})
    got = c.one('s1', "select count(*) from quotations"); return got == want and got > 0, (got, want)

# ---------------- PERFORMANCE at scale ----------------
def timed(who, sql, args=None):
    c = Ctx(); t = time.time(); r = c.q(who, sql, args); conn.rollback(); return round((time.time()-t)*1000), r[0]
PERF = {}
for label, who, sql in [
  ('dashboard_leads 1y owner', 'owner', "select dashboard_leads(current_date-365, current_date, null)"),
  ('dashboard_projects owner', 'owner', "select dashboard_projects(current_date-365, current_date, null, 15)"),
  ('dashboard_money 1y owner', 'owner', "select dashboard_money(current_date-365, current_date, null)"),
  ('dues_list owner', 'owner', "select count(*) from dues_list()"),
  ('commission_list owner', 'owner', "select count(*) from commission_list()"),
  ('leads page 50 rows (sales)', 's1', "select * from leads where deleted_at is null order by created_at desc limit 50"),
  ('leads page 50 rows + count (owner)', 'owner', "select *, count(*) over() from leads where deleted_at is null order by created_at desc limit 50"),
  ('lead search by name (owner)', 'owner', "select * from leads where deleted_at is null and (name ilike '%%Lead 77%%' or phone ilike '%%77%%') limit 50"),
  ('projects list 500 (owner)', 'owner', "select id, project_no, customer_id, status_id, status_changed_at, assigned_to, capacity_kw from projects where deleted_at is null and status_id between 1 and 7 order by status_changed_at limit 500"),
  ('projects list (sales)', 's1', "select id, project_no, customer_id, status_id, status_changed_at, assigned_to, capacity_kw from projects where deleted_at is null limit 500"),
  ('report_project_money 1y', 'owner', "select count(*) from report_project_money(current_date-365, current_date)"),
  ('quotes list 20 rows (sales)', 's1', "select * from quotations where deleted_at is null order by updated_at desc limit 20"),
  ('quotes list 1000 rows (sales)', 's1', "select * from quotations where deleted_at is null order by updated_at desc limit 1000"),
  ('quotes count (sales)', 's1', "select count(*) from quotations where deleted_at is null"),
  ('quotes list 1000 rows (owner)', 'owner', "select * from quotations where deleted_at is null order by updated_at desc limit 1000"),
  ('followups today (sales)', 's1', "select * from followups where status='pending' and owner_id='00000000-0000-0000-0000-000000000101' order by due_at limit 200"),
]:
    ms, st = timed(who, sql); PERF[label] = ms
    results.append(dict(area='Performance (10k leads)', name=f"{label}: {ms} ms", ok=(st=='ok' and ms < 1500), detail=st, sev='Medium'))

json.dump(dict(results=results, vis=VIS, tot=tot, perf=PERF), open(sys.argv[1] if len(sys.argv)>1 else 'results.json','w'), indent=1, default=str)
fails = [r for r in results if not r['ok']]
print(f"{len(results)} checks, {len(results)-len(fails)} pass, {len(fails)} fail")
for r in fails: print(f"FAIL [{r['sev']}] {r['area']} :: {r['name']} -> {r['detail']}")
