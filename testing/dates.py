"""Cross-check PostgreSQL batch matching against direct JSON reconciliation."""
import csv,io,json,os,urllib.request,secrets
from pathlib import Path
from sqlalchemy import create_engine,text

def test_dates():
    assert os.environ['DATABASE_URL'].endswith('/ledgerly_qa')
    assert os.environ['REDIS_PREFIX'].startswith('ledgerly-qa-')
    base='http://127.0.0.1:'+os.environ['QA_PORT']
    headers={'Content-Type':'application/json'}
    def request(path,body=None,kind='application/json'):
        payload=json.dumps(body).encode() if kind=='application/json' and body is not None else body
        req=urllib.request.Request(base+path,data=payload,headers={**headers,'Content-Type':kind})
        with urllib.request.urlopen(req,timeout=10) as resp:return json.load(resp)
    token=request('/auth/login',dict(email='admin@example.org',password=os.environ['QA_PASSWORD']))['access_token']
    headers['Authorization']='Bearer '+token
    dates={
        'same_day':('2026-01-01','2026-01-01T00:00:00Z','MATCHED'),
        'previous_day':('2026-01-01','2025-12-31T12:00:00Z','DATE_MISMATCH'),
        'naive_time':('2026-01-01T02:00:00','2026-01-01T02:00:00Z','MATCHED'),
        'explicit_offset':('2026-01-01T01:00:00+05:30','2025-12-31T19:30:00Z','MATCHED'),
        'utc_boundary':('2025-12-31T23:59:59Z','2026-01-01T00:00:00Z','DATE_MISMATCH'),
    }
    batches={}
    direct={}
    for idx,side in enumerate(['source_a','source_b']):
        data=[dict(transaction_reference=k,amount='2.00',currency='GBP',status='SUCCESS',transaction_date=v[idx]) for k,v in dates.items()]
        direct[side]=data
        f=io.StringIO()
        w=csv.DictWriter(f,fieldnames=[*data[0],'source'])
        w.writeheader()
        for row in data:w.writerow(dict(row,source=side))
        boundary=secrets.token_hex(16)
        body=f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="time.csv"\r\nContent-Type: text/csv\r\n\r\n{f.getvalue()}\r\n--{boundary}--\r\n'.encode()
        batches[side+'_batch_id']=request('/transactions/import-csv',body,'multipart/form-data; boundary='+boundary)['batch_id']
    def mapping(results):return {r['transaction_reference']:r['status'] for r in results}
    raw=mapping(request('/reconcile',direct))
    preview=mapping(request('/reconcile/batches',batches))
    run=request('/reconciliation-runs',batches)
    saved=mapping(request('/reconciliation-runs/'+str(run['id'])+'/results'))
    with create_engine(os.environ['DATABASE_URL']).connect() as db:
        zone=db.scalar(text('show timezone'))
        stored=dict(db.execute(text("select transaction_reference,cast(transaction_date at time zone 'UTC' as text) from transactions where batch_id=:id"),dict(id=batches['source_a_batch_id'])).all())
    assert zone == os.environ["PGTZ"]
    checks=[]
    for key,(a,b,expected) in dates.items():
        actual=[source[key] for source in [raw,preview,saved]]
        checks.append(dict(name=key,input=[a,b],db_zone=zone,stored_a_utc=stored[key],expected=expected,actual=actual,ok=actual==[expected]*3))
    Path('testing/output/dates-utc.json' if zone=='UTC' else 'testing/output/dates.json').write_text(json.dumps(checks,indent=2))
    assert all(r['ok'] for r in checks)
