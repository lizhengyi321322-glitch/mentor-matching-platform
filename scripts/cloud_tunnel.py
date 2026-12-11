"""Minimal Localtunnel protocol client for a synthetic-data, short-term demo.

Uses the public Localtunnel allocation endpoint and TCP relay, matching the npm
client protocol. No account, credential, or inbound firewall rule is required.
"""
import asyncio
import ipaddress
import json
import os
from pathlib import Path
import secrets
import socket
import ssl
import time
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

ROOT=Path(__file__).resolve().parent.parent
DATA=ROOT/'instance'

def allocate():
    name_file=DATA/'tunnel-name.txt'
    if not name_file.exists():
        name_file.write_text('yanlu-'+secrets.token_hex(6),encoding='ascii')
    name=name_file.read_text(encoding='ascii').strip()
    request=Request('https://localtunnel.me/'+name,headers={'User-Agent':'Yanlu-Cloud-Demo/1.0'})
    from pip._vendor import certifi
    context=ssl.create_default_context(cafile=certifi.where())
    with urlopen(request,timeout=25,context=context) as response:
        info=json.load(response)
    parsed=urlsplit(info.get('url',''))
    if parsed.scheme!='https' or not parsed.hostname or not parsed.hostname.endswith('.loca.lt'):
        raise ValueError('Unexpected tunnel allocation URL.')
    port=int(info['port'])
    if not 1<=port<=65535:
        raise ValueError('Unexpected tunnel port.')
    remote=info.get('ip') or 'localtunnel.me'
    if info.get('ip') and not ipaddress.ip_address(remote).is_global:
        raise ValueError('Relay must be a public address.')
    return remote,port,info['url'],min(10,max(1,int(info.get('max_conn_count',5))))

async def pump(reader,writer):
    try:
        while data:=await reader.read(65536):
            writer.write(data)
            await writer.drain()
    finally:
        try:writer.close()
        except OSError:pass

async def run():
    DATA.mkdir(exist_ok=True)
    remote,port,url,count=await asyncio.to_thread(allocate)
    state={'connected':0,'last_connected':time.monotonic()}
    async def worker():
        while True:
            rwriter=lwriter=None
            connected=False
            try:
                rreader,rwriter=await asyncio.wait_for(asyncio.open_connection(remote,port),15)
                rwriter.get_extra_info('socket').setsockopt(socket.SOL_SOCKET,socket.SO_KEEPALIVE,1)
                lreader,lwriter=await asyncio.wait_for(asyncio.open_connection('127.0.0.1',int(os.environ.get('YANLU_APP_PORT','3001'))),5)
                state['connected']+=1;connected=True;state['last_connected']=time.monotonic()
                (DATA/'public-url.txt').write_text(url,encoding='ascii')
                (DATA/'tunnel-provider.txt').write_text('localtunnel',encoding='ascii')
                tasks=[asyncio.create_task(pump(rreader,lwriter)),asyncio.create_task(pump(lreader,rwriter))]
                try:
                    done,pending=await asyncio.wait(tasks,return_when=asyncio.FIRST_COMPLETED)
                    for task in pending:task.cancel()
                    await asyncio.gather(*tasks,return_exceptions=True)
                finally:
                    for task in tasks:
                        if not task.done():task.cancel()
            except (OSError,asyncio.TimeoutError) as error:
                print(type(error).__name__+': '+str(error),flush=True)
                await asyncio.sleep(3)
            finally:
                if connected:state['connected']-=1
                for writer in (rwriter,lwriter):
                    if writer:
                        writer.close()
                        try:await writer.wait_closed()
                        except OSError:pass
            await asyncio.sleep(.3)
    tasks=[asyncio.create_task(worker()) for _ in range(count)]
    try:
        while True:
            await asyncio.sleep(10)
            (DATA/'tunnel-status.json').write_text(json.dumps({'url':url,'connected':state['connected'],'updated':time.time()}),encoding='utf-8')
            if state['connected']==0 and time.monotonic()-state['last_connected']>90:
                raise ConnectionError('No live relay connection for 90 seconds; reallocating.')
    finally:
        for task in tasks:task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)

if __name__=='__main__':
    asyncio.run(run())
