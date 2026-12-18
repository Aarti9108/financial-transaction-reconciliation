"""Only read-only PostgreSQL queries and public GETs. No connection details in output."""
import hashlib,json,urllib.request,sys,os
from datetime import timezone,datetime
from decimal import Decimal
from collections import Counter
from pathlib import Path
from sqlalchemy import text,inspect
sys.path.insert(0,os.getcwd())
from backend.database import engine
def verify():
    out={}
    assert engine.dialect.name=="postgresql"
    with engine.connect() as db:
        db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        def q(sql):return db.execute(text(sql)).scalar()
        def rows(table):return db.execute(text("select * from "+table+" order by id")).mappings().all()
        assert q("show transaction_read_only")=="on"
        out["engine"]=q("show server_version").split()[0]
        out["database_id"]=hashlib.sha256(q("select current_database()").encode()).hexdigest()[:12]
        before=q("select clock_timestamp()")
        for port,path in [(8000,'/health'),(5173,'/api/health')]:
            with urllib.request.urlopen(f'http://localhost:{port}{path}',timeout=5) as resp:
                out[str(port)]=json.load(resp)=={'status':'healthy','redis':'connected'}
        db.execute(text('select pg_stat_clear_snapshot()'))
        out["health_connection"]=bool(db.execute(text("""select count(*) from pg_stat_activity where datname=current_database() and pid<>pg_backend_pid() and query_start>=:time and upper(trim(query)) in ('ROLLBACK','SELECT 1','ROLLBACK;')"""),{'time':before}).scalar())
        out['revision']=q('select version_num from alembic_version')
        tx,batches,runs,results=map(rows,['transactions','import_batches','reconciliation_runs','reconciliation_results'])
        out['counts']=[len(t) for t in [tx,batches,runs,results]]
        out['unbatched']=sum(t.batch_id is None for t in tx)
        out['legacy']=sum(t.run_id is None for t in results)
        out['fk']=sorted([f['constrained_columns'][0]+'->'+f['referred_table'] for t in ('transactions','reconciliation_runs','reconciliation_results') for f in inspect(db).get_foreign_keys(t)])
        bids={b.id for b in batches}
        out['links']=all(t.batch_id is None or t.batch_id in bids for t in tx) and all(r.source_a_batch_id in bids and r.source_b_batch_id in bids for r in runs) and all(t.run_id is None or t.run_id in {r.id for r in runs} for t in results)
        out['batches']=all(b.transaction_count==sum(t.batch_id==b.id for t in tx) for b in batches)
        out['run_checks']=[]
        for run in runs:
            rr=[r for r in results if r.run_id==run.id]
            counts=Counter(r.status for r in rr)
            ids=(run.source_a_batch_id,run.source_b_batch_id)
            refs={t.transaction_reference for t in tx if t.batch_id in ids}
            ok=refs=={r.transaction_reference for r in rr} and len(rr)==len(refs)==run.total_references and counts['MATCHED']==run.matched_count and len(rr)-counts['MATCHED']==run.discrepancy_count
            snap=True
            for r in rr:
                if r.status=='MATCHED':
                    snap &= r.details is None
                    continue
                for key,b in zip(('source_a','source_b'),ids):
                    expected=[(t.id,t.currency,t.amount,t.status,t.transaction_date.astimezone(timezone.utc)) for t in tx if t.batch_id==b and t.transaction_reference==r.transaction_reference]
                    details=r.details or {}
                    actual=[(s['transaction_id'],s['currency'],Decimal(s['amount']),s['status'],datetime.fromisoformat(s['transaction_date'])) for s in details.get(key,[])]
                    snap &= expected==actual and details.get(key+'_count')==len(expected)
            out['run_checks'].append([run.id,len(rr),counts['MATCHED'],len(rr)-counts['MATCHED'],ok,snap])
        out['fingerprint']=hashlib.sha256(repr([tx,batches,runs,results]).encode()).hexdigest()[:16]
        from sqlalchemy.orm import Session
        from backend import analytics
        with Session(bind=db) as orm:
            summary=analytics.dashboard(orm)
            out["dashboard"]=[summary[k] for k in ("total_transactions","total_import_batches","total_reconciliation_runs","match_rate","discrepancy_rate")]
            out["trend_totals"]=list(db.execute(text("select count(*),sum(total_references),sum(matched_count),sum(discrepancy_count) from reconciliation_runs")).one())
            out["groups"]=q("select count(*) from (select distinct currency,status,source from transactions) t")
        with urllib.request.urlopen("http://127.0.0.1:8000/openapi.json",timeout=5) as r:
            paths=json.load(r)["paths"]
            out["auth_routes"]=sorted(k for k in paths if k.startswith('/auth/'))
            out["directory"]="get" in paths.get("/users",{})
    return out
if __name__=='__main__':
    try:print(json.dumps(verify()))
    except Exception as e:print(type(e).__name__,e.__traceback__.tb_next.tb_lineno);sys.exit(1)
