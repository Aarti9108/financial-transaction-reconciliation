"""Opt-in tests for the disposable PostgreSQL cluster provisioned by run.py."""
import csv,io,json,os,urllib.request,urllib.error,secrets
from pathlib import Path
from decimal import Decimal
from datetime import datetime,timezone
from sqlalchemy import create_engine,text
from redis import Redis
import pytest

def test_contracts():
    assert os.environ['DATABASE_URL'].endswith('/ledgerly_qa')
    assert os.environ['REDIS_PREFIX'].startswith('ledgerly-qa-')
    sql=create_engine(os.environ['DATABASE_URL'])
    prefix=os.environ['REDIS_PREFIX']+':v1:analytics:'
    redis=Redis.from_url(os.environ['REDIS_URL'])
    pwd=os.environ['QA_PASSWORD']
    base='http://127.0.0.1:'+os.environ['QA_PORT']
    evidence=Path('testing/output/api.json')
    checks=[]
    def check(name,actual,expected):
        checks.append(dict(name=name,expected=expected,actual=actual,ok=actual==expected))
        evidence.write_text(json.dumps(checks,indent=2))
    def query(statement):
        with sql.connect() as db:
            return db.execute(text(statement)).all()
    def counts():
        return list(query("select (select count(*) from transactions),(select count(*) from import_batches)")[0])
    auth={}
    def req(path,role='admin',data=None,method=None,file=None):
        headers={}
        if role:headers['Authorization']='Bearer '+auth[role]
        body=None
        if file is not None:
            boundary=secrets.token_hex(12)
            headers['Content-Type']='multipart/form-data; boundary='+boundary
            body=(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="qa.csv"\r\nContent-Type: text/csv\r\n\r\n'+file+f'\r\n--{boundary}--\r\n').encode()
        elif data is not None:
            headers['Content-Type']='application/json'
            body=json.dumps(data).encode()
        try:
            r=urllib.request.urlopen(urllib.request.Request(base+path,data=body,headers=headers,method=method),timeout=15)
        except urllib.error.HTTPError as exc:r=exc
        with r:
            raw=r.read().decode()
            return r.status, json.loads(raw) if 'json' in r.headers.get('Content-Type','') else raw
    def login(role,password=pwd):
        status,info=req('/auth/login',None,dict(email=role+'@example.org',password=password))
        if status==200:auth[role]=info['access_token']
        return status
    def user(role):
        return dict(email=role+'@example.org',password=pwd,role=role.upper())
    check('anonymous summary',req('/analytics/summary',None)[0],401)
    check('bad password',login('admin','wrong'),401)
    check('admin login',login('admin'),200)
    ids={}
    for role in ['analyst','viewer']:
        code,u=req('/users',data=user(role))
        check('create '+role,code,201)
        ids[role]=u['id']
        check('login '+role,login(role),200)
    for title,body,code in [('duplicate email',user('viewer'),409),('invalid email',dict(user('viewer'),email='no'),422),('short password',dict(user('viewer'),password='tiny'),422),('blank password',dict(user('viewer'),password=' '*20),422)]:
        check(title,req('/users',data=body)[0],code)
    def active(i,v):return req(f'/users/{i}/active',data={'is_active':v},method='PATCH')[0]
    check('unknown account',active(999999,False),404)
    check('deactivate',active(ids['viewer'],False),200)
    check('disabled login',login('viewer'),401)
    check('disabled token',req('/auth/me','viewer')[0],401)
    check('reactivate',active(ids['viewer'],True),200)
    check('old token after reactivation',req('/auth/me','viewer')[0],401)
    check('restored login',login('viewer'),200)
    check('empty summary',req('/analytics/summary')[1],dict(total_transactions=0,total_import_batches=0,total_reconciliation_runs=0,latest_run=None,match_rate=0,discrepancy_rate=0))
    gen=redis.get(prefix+'summary:generation')
    header='transaction_reference,source,amount,currency,status,transaction_date\n'
    def row(ref,side='A',amount='10.01',currency='USD',status='SUCCESS',day='2026-01-01'):
        return ','.join([ref,side,amount,currency,status,day])+'\n'
    def upload(f,role='admin'):return req('/transactions/import-csv',role,file=f)
    start=header+row('GOOD')
    cases=[('empty','',400),('headers only',header,400),('columns','amount\n1',400),('bad amount',start+row('X',amount='xyz'),422),('fraction',start+row('X',amount='1.001'),422),('zero',start+row('X',amount='0'),422),('bad date',start+row('X',day='2026-02-30'),422),('unknown status',start+row('X',status='OTHER'),422),('malformed',start+'"broken',400)]
    for name,data,code in cases:
        check('reject '+name+' atomically',[upload(data)[0],counts()],[code,[0,0]])
    refs=dict(OK='MATCHED',DUP='DUPLICATE_TRANSACTION',FX='CURRENCY_MISMATCH',AMT='AMOUNT_MISMATCH',DATE='DATE_MISMATCH',STATE='STATUS_MISMATCH',LEFT='MISSING_IN_SOURCE_B',RIGHT='MISSING_IN_SOURCE_A')
    a=header+''.join(row(ref) for ref in refs if ref!='RIGHT')+row('DUP')
    b=header+''.join(row(ref,'B',amount='10.02' if ref=='AMT' else '10.01',currency='INR' if ref=='FX' else 'USD',day='2026-01-02' if ref=='DATE' else '2026-01-01',status='FAILED' if ref=='STATE' else 'SUCCESS') for ref in refs if ref!='LEFT')
    check('viewer import',upload(a,'viewer')[0],403)
    check('admin import',upload(a)[0],200)
    check('duplicate file atomic',[upload(a)[0],counts()],[409,[8,1]])
    check('analyst import',upload(b,'analyst')[0],200)
    check('batch links',[list(x) for x in query('select batch_id,count(*) from transactions group by batch_id order by batch_id')],[[1,8],[2,7]])
    check('redis invalidated on import',bool(gen and gen!=redis.get(prefix+'summary:generation')),True)
    path='/reconciliation-runs'
    body=dict(source_a_batch_id=1,source_b_batch_id=2)
    check('same batch',req(path,data=dict(body,source_b_batch_id=1))[0],400)
    check('missing batch',req(path,data=dict(body,source_b_batch_id=999))[0],404)
    for role in ['admin','analyst','viewer']:
        check(role+' create run',req(path,role,body)[0],403 if role=='viewer' else 201)
        for route in ['/analytics/summary',path+'/1/results',path+'/1/export']:
            check(role+' '+route,req(route,role)[0],200)
        if role!='admin':
            check(role+' create account',req('/users',role,user('viewer'))[0],403)
            check(role+' change account',req('/users/1/active',role,dict(is_active=True),'PATCH')[0],403)
    results=req(path+'/1/results')[1]
    values={r['transaction_reference']:r['status'] for r in results}
    for ref,status in refs.items():check('outcome '+ref,values.get(ref),status)
    source={i:(batch,ref,amt,cur,state,dt) for i,batch,ref,amt,cur,state,dt in query('select id,batch_id,transaction_reference,amount,currency,status,transaction_date from transactions')}
    ok=True
    for r in results:
        if r['status']=='MATCHED':
            ok &= r['details'] is None
            continue
        for n,k in enumerate(['source_a','source_b'],1):
            records=r['details'][k]
            ok &= {v['transaction_id'] for v in records}=={i for i,t in source.items() if t[:2]==(n,r['transaction_reference'])}
            ok &= all(source[v['transaction_id']][2:]==(Decimal(v['amount']),v['currency'],v['status'],datetime.fromisoformat(v['transaction_date'])) for v in records)
    check('snapshot fidelity',ok,True)
    summary=req('/analytics/summary')[1]
    check('dashboard vs SQL',[summary['total_transactions'],summary['total_import_batches'],summary['total_reconciliation_runs'],summary['latest_run']['id'],summary['match_rate'],summary['discrepancy_rate']],counts()+list(query('select count(*),max(id) from reconciliation_runs')[0])+[12.5,87.5])
    stats=req('/analytics/runs/1')[1]
    check('distribution',stats['discrepancy_distribution'],{v:1 for v in refs.values() if v!='MATCHED'})
    check('duplicate and missing metrics',[stats['source_a']['duplicate_rows'],stats['source_a']['missing_references'],stats['source_b']['missing_references']],[1,1,1])
    trends=req('/analytics/trends')[1]
    check('UTC trends',trends,[dict(day=datetime.now(timezone.utc).date().isoformat(),run_count=2,reference_checks=16,matched_count=2,discrepancy_count=14,match_rate=12.5,discrepancy_rate=87.5)])
    groups=req('/analytics/transactions')[1]
    check('currency totals',sorted([g['source'],g['currency'],g['status'],g['total_amount']] for g in groups),[['A','USD','SUCCESS','80.08'],['B','INR','SUCCESS','10.01'],['B','USD','FAILED','10.01'],['B','USD','SUCCESS','50.06']])
    check('currency filter',len(req('/analytics/transactions?currency=INR')[1]),1)
    check('history newest first',[r['id'] for r in req(path)[1]],[2,1])
    check('run page',[r['id'] for r in req(path+'?skip=1&limit=1')[1]],[1])
    check('result page',req(path+'/1/results?skip=2&limit=2')[1]==results[2:4],True)
    check('filter results',len(req(path+'/1/results?status=MATCHED')[1]),1)
    check('pagination bounds',req(path+'?limit=501')[0],400)
    for suffix in ('','?status=AMOUNT_MISMATCH'):
        parsed=list(csv.DictReader(io.StringIO(req(path+'/1/export'+suffix)[1])))
        assert all('+00:00' in x['details'] for x in parsed if x['details'])
        check('CSV exact data '+suffix,[(x['run_id'],x['transaction_reference'],x['status'],json.loads(x['details'].replace('+00:00','Z') or 'null')) for x in parsed]==[('1',r['transaction_reference'],r['status'],r['details']) for r in results if not suffix or r['status']=='AMOUNT_MISMATCH'],True)
    check('redis cached summary',any(0<redis.ttl(k)<=30 for k in redis.scan_iter(prefix+'summary:*')),True)
    # Two real concurrent requests share one generation. Exactly one rotates.
    from concurrent.futures import ThreadPoolExecutor
    from http.cookies import SimpleCookie
    import threading
    data=json.dumps(dict(email="admin@example.org",password=pwd)).encode()
    with urllib.request.urlopen(urllib.request.Request(base+"/auth/login",data,{"Content-Type":"application/json"})) as response:
        cookie=SimpleCookie(response.headers['Set-Cookie'])
        old=next(iter(cookie.values())).OutputString().split(';')[0]
    barrier=threading.Barrier(2)
    def refresh_once(_):
        barrier.wait()
        try:
            with urllib.request.urlopen(urllib.request.Request(base+"/auth/refresh",b'',{"Cookie":old,"X-Ledgerly":"1"}),timeout=10) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code
    with ThreadPoolExecutor(2) as pool:
        check("PostgreSQL simultaneous rotation",sorted(pool.map(refresh_once,range(2))),[200,409])
    check("legacy directory forbidden",req('/users','viewer')[0],403)
    check("analyst directory forbidden",req('/users','analyst')[0],403)
    check("admin directory",req('/users?role=VIEWER&active=true')[1]['total'],1)
    assert all(c['ok'] for c in checks)
