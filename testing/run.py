"""Run from repository root. Only a fresh local cluster receives writes."""
from pathlib import Path
import subprocess as sp,os,secrets,socket,tempfile,time,sys,json,urllib.request,contextlib,traceback
from redis import Redis
import psycopg
ROOT=Path.cwd()
BIN=Path('C:/Program Files/PostgreSQL/17/bin')
OUT=ROOT/'testing/output'
def port():
    with socket.socket() as s:
        s.bind(('127.0.0.1',0))
        return s.getsockname()[1]
def run(*args,**kw):
    if str(args[0]).endswith('pg_ctl.exe'):
        return sp.run(args,stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.DEVNULL,timeout=90)
    return sp.run(args,capture_output=True,timeout=300,**kw)
@contextlib.contextmanager
def serve(env):
    p=sp.Popen([sys.executable,'-m','uvicorn','backend.main:app','--port',env['QA_PORT'],'--host','127.0.0.1','--no-access-log'],env=env,stdout=sp.DEVNULL,stderr=sp.DEVNULL)
    try:
        for _ in range(80):
            if p.poll() is not None:raise RuntimeError('startup')
            try:
                with urllib.request.urlopen('http://127.0.0.1:'+env['QA_PORT']+'/health',timeout=2) as r:
                    if json.load(r)['status']=='healthy':break
            except OSError:pass
            time.sleep(.25)
        else:raise RuntimeError('health')
        yield
    finally:
        p.terminate();p.wait(timeout=10)
def main():
    OUT.mkdir(exist_ok=True)
    pw=secrets.token_hex(32)
    prefix='ledgerly-qa-'+secrets.token_hex(10)
    cache=Redis(host='127.0.0.1',port=6379,db=0,socket_timeout=2)
    assert cache.ping() and not list(cache.scan_iter(prefix+':*'))
    with tempfile.TemporaryDirectory(prefix='ledgerly-qa-') as base:
        db=Path(base)/'pg'
        print('initializing',flush=True)
        key=Path(base)/'key';key.write_text(pw+'\n')
        result=run(BIN/'initdb.exe','-D',db,'--auth=scram-sha-256','--pwfile='+str(key),'--encoding=UTF8','--locale=C','-U','qa',input=(pw+'\n').encode())
        key.unlink()
        if result.returncode:
            raise RuntimeError('init failed')
        pg=port()
        print('starting',flush=True)
        p=run(BIN/'pg_ctl.exe','-D',db,'-o',f'-p {pg} -h 127.0.0.1','-l',Path(base)/'log','-w','start')
        if p.returncode:raise RuntimeError('start')
        try:
            print('started',flush=True)
            opts=dict(host='127.0.0.1',port=pg,user='qa',password=pw)
            with psycopg.connect(**opts,dbname='postgres',autocommit=True) as conn:
                conn.execute('CREATE DATABASE ledgerly_qa')
            env=dict(os.environ,PYTHON_DOTENV_DISABLED='1',DATABASE_URL=f'postgresql+psycopg://qa:{pw}@127.0.0.1:{pg}/ledgerly_qa',
                     JWT_SECRET_KEY=secrets.token_hex(48),JWT_EXPIRE_MINUTES='30',CORS_ORIGINS='',REDIS_PREFIX=prefix,
                     REDIS_URL='redis://127.0.0.1:6379/0',QA_PORT=str(port()),QA_PASSWORD=secrets.token_hex(25),PYTHONPATH=str(ROOT))
            zone = "UTC" if "--utc" in sys.argv else "Asia/Calcutta"
            env["PGTZ"] = zone
            for action, target in [("upgrade","d7e91f3582ca"), ("upgrade","head"),
                                   ("downgrade","d7e91f3582ca"), ("upgrade","head")]:
                if run(sys.executable,'-m','alembic',action,target,env=env).returncode:
                    raise RuntimeError("isolated migration")
            print("Migration round trip passed",zone,flush=True)
            from argon2 import PasswordHasher
            with psycopg.connect(**opts,dbname='ledgerly_qa',autocommit=True) as conn:
                conn.execute("insert into users(email,password_hash,role,is_active,token_version) values (%s,%s,'ADMIN',true,1)",('admin@example.org',PasswordHasher().hash(env['QA_PASSWORD'])))
                def state():
                    return conn.execute("select (select count(*) from transactions),(select count(*) from import_batches),(select count(*) from reconciliation_runs),(select count(*) from reconciliation_results)").fetchone()
                print('isolated postgres ready',flush=True)
                with serve(env):
                    if '--dates-only' not in sys.argv:
                        t=run(sys.executable,'-m','pytest','--confcutdir=testing','-p','no:cacheprovider','-q','--tb=no','testing/contracts.py',env=env)
                        for l in t.stdout.decode(errors='ignore').splitlines():
                            if l.startswith(('FAILED testing/','ERROR testing/')):print(l.split(' - ')[0])
                        print('pytest exit',t.returncode,flush=True)
                    initial=state()
                with serve(env):
                    print('restart',initial,initial==state(),flush=True)
                    if '--dates-only' not in sys.argv:
                        js=run('node','testing/browser.mjs',input=json.dumps(dict(password=env['QA_PASSWORD'],port=env['QA_PORT'])).encode())
                        print('browser',js.returncode,js.stdout.decode(errors='ignore')[-1200:],flush=True)
                    dates=run(sys.executable,'-m','pytest','--confcutdir=testing','-p','no:cacheprovider','-q','--tb=no','testing/dates.py',env=env)
                    print('date checks pytest exit',dates.returncode,flush=True)
                    if dates.returncode or ('--dates-only' not in sys.argv and (t.returncode or js.returncode)):
                        sys.exit(1)
        finally:
            run(BIN/'pg_ctl.exe','-D',db,'-m','fast','-w','stop')
            for k in cache.scan_iter(prefix+':*'):cache.expire(k,1)
if __name__=='__main__':
    try:main()
    except Exception as exc:
        print(type(exc).__name__,[(Path(f.filename).name,f.lineno) for f in traceback.extract_tb(exc.__traceback__)][-5:]);sys.exit(1)
