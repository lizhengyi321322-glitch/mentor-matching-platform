"""Keep the restricted cloud demo and temporary HTTPS relay running."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.request import urlopen

ROOT=Path(__file__).resolve().parent.parent
DATA=ROOT/'instance'
DATA.mkdir(exist_ok=True)
APP_PORT=3010
os.environ['YANLU_APP_PORT']=str(APP_PORT)
sys.path.insert(0,str(ROOT/'scripts'))
from backup_demo import backup

def start(command,label):
    log=DATA/(label+'.log')
    if log.exists() and log.stat().st_size>2*1024*1024:
        previous=log.with_suffix('.previous.log')
        os.replace(log,previous)
    with log.open('ab',buffering=0) as output:
        return subprocess.Popen(command,cwd=ROOT,stdout=output,stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)

def healthy():
    try:
        with urlopen(f'http://127.0.0.1:{APP_PORT}/health',timeout=3) as response:
            return json.load(response).get('status')=='ok'
    except Exception:return False

def main():
    # A Windows byte-range lock prevents two scheduled launches sharing a port.
    lock=(DATA/'cloud-supervisor.lock').open('a+b')
    lock.seek(0);lock.write(b'1');lock.flush();lock.seek(0)
    if os.name=='nt':
        import msvcrt
        try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:return
    app_process=tunnel_process=None
    app_failures=0;last_backup=0;started=time.time();tunnel_started=0
    cf=DATA/'tools'/'cloudflared.exe'
    cf_hash='d0e5ea55d46d0d28e5b55029f5a960b08751594634eb75e43652aeeb0082bcba'
    provider='cloudflare' if cf.exists() and hashlib.sha256(cf.read_bytes()).hexdigest()==cf_hash else 'localtunnel'
    try:
        while True:
            if app_process is None or app_process.poll() is not None:
                app_process=start([sys.executable,str(ROOT/'scripts'/'run_private_demo.py'),'--https-proxy','--port',str(APP_PORT)],'cloud-app')
                app_failures=0
            ok=healthy()
            app_failures=0 if ok else app_failures+1
            if app_failures>=12:
                app_process.terminate();app_process.wait(timeout=15);app_process=None
                app_failures=0
            if ok and (tunnel_process is None or tunnel_process.poll() is not None):
                tunnel_started=time.time()
                if provider=='cloudflare':
                    tunnel_process=start([str(cf),'tunnel','--url',f'http://127.0.0.1:{APP_PORT}','--no-autoupdate','--protocol','http2','--edge-ip-version','4'],'cloud-tunnel')
                else:
                    tunnel_process=start([sys.executable,str(ROOT/'scripts'/'cloud_tunnel.py')],'cloud-tunnel')
            if tunnel_process and provider=='cloudflare':
                log=(DATA/'cloud-tunnel.log').read_text(encoding='utf-8',errors='replace')[-100000:]
                urls=re.findall(r'https://[a-z0-9-]+\.trycloudflare\.com',log)
                if urls and 'Registered tunnel connection' in log:
                    (DATA/'public-url.txt').write_text(urls[-1],encoding='ascii')
                    (DATA/'tunnel-provider.txt').write_text('cloudflare',encoding='ascii')
                elif time.time()-tunnel_started>90:
                    tunnel_process.terminate();tunnel_process.wait(timeout=15);tunnel_process=None
                    provider='localtunnel'
            if ok and time.time()-last_backup>24*3600:
                try:
                    backup(DATA/'restricted-demo'/'yanlu.sqlite3',DATA/'backups')
                    last_backup=time.time()
                except Exception as error:print('Backup: '+str(error),flush=True)
            info={'machine':os.environ.get('COMPUTERNAME'),'started':started,'updated':time.time(),
                'app_healthy':ok,'app_pid':app_process.pid if app_process else None,
                'tunnel_pid':tunnel_process.pid if tunnel_process else None,'provider':provider,'last_backup':last_backup}
            (DATA/'cloud-status.json').write_text(json.dumps(info),encoding='utf-8')
            time.sleep(5)
    finally:
        for child in (tunnel_process,app_process):
            if child and child.poll() is None:
                child.terminate()
                try:child.wait(timeout=15)
                except subprocess.TimeoutExpired:child.kill()
        lock.close()

if __name__=='__main__':main()
