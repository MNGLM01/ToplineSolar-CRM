import psycopg2, threading, time
def conn(uid):
    c = psycopg2.connect(dbname='crm', user='postgres', host='/var/run/postgresql'); c.autocommit=True; cur=c.cursor()
    cur.execute("select set_config('request.jwt.claim.sub',%s,false)", (uid,)); cur.execute("set role authenticated"); return c, cur
OWNER='00000000-0000-0000-0000-000000000001'
admin = psycopg2.connect(dbname='crm', user='postgres', host='/var/run/postgresql'); admin.autocommit=True; a=admin.cursor()
a.execute("select id from leads where assigned_to='00000000-0000-0000-0000-000000000103' and id not in (select lead_id from customers) and stage_id<8 limit 1"); lid=a.fetchone()[0]
a.execute("select id from quotations limit 1"); qid=a.fetchone()[0]
res = {'convert':[], 'revise':[], 'dupe':[]}
def run(kind, fn):
    c, cur = conn(OWNER)
    try: cur.execute(*fn); res[kind].append('ok')
    except Exception as e: res[kind].append(str(e).split('\n')[0][:70])
th = []
for i in range(20):
    th.append(threading.Thread(target=run, args=('convert', ("select convert_lead(%s,3,'On-grid',180000,'Cash')", (lid,)))))
    th.append(threading.Thread(target=run, args=('revise', ("select revise_quotation(%s)", (qid,)))))
    th.append(threading.Thread(target=run, args=('dupe', ("insert into leads(name, phone) values ('race','9888877777')", ()))))
[t.start() for t in th]; [t.join() for t in th]
from collections import Counter
for k,v in res.items(): print(k, Counter(v))
a.execute("select count(*) from customers where lead_id=%s", (lid,)); print('customers for lead', a.fetchone())
a.execute("select count(*) from leads where phone='9888877777'"); print('race leads', a.fetchone())
# cleanup created rows
a.execute("select set_config('request.jwt.claim.sub',%s,false)", (OWNER,))
# load: 15 sales users x 10 lead-page loads concurrently
times=[]
def load(i):
    c, cur = conn('00000000-0000-0000-0000-0000000001%02d' % (1+i%15))
    for _ in range(10):
        t=time.time(); cur.execute("select *, count(*) over() from leads where deleted_at is null order by created_at desc limit 50"); cur.fetchall(); times.append(time.time()-t)
ths=[threading.Thread(target=load,args=(i,)) for i in range(15)]; t0=time.time(); [t.start() for t in ths]; [t.join() for t in ths]
times.sort(); print('15 sales x10 lead list loads: p50 %.0fms p95 %.0fms max %.0fms wall %.1fs' % (times[len(times)//2]*1000, times[int(len(times)*.95)]*1000, times[-1]*1000, time.time()-t0))
