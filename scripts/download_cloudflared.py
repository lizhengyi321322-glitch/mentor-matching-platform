"""Fetch the official, pinned Cloudflare release and verify its published digest."""
import hashlib
import json
import os
import ssl
from pathlib import Path
import urllib.request

ROOT=Path(__file__).resolve().parent.parent
VERSION='2026.12.0'
SHA256='d0e5ea55d46d0d28e5b55029f5a960b08751594634eb75e43652aeeb0082bcba'
def main():
    directory=ROOT/'instance'/'tools';directory.mkdir(parents=True,exist_ok=True)
    target=directory/'cloudflared.exe';part=directory/'cloudflared.download'
    status=directory/'download-status.json'
    urls=[f'https://github.com/cloudflare/cloudflared/releases/download/{VERSION}/cloudflared-windows-amd64.exe',
        'https://api.github.com/repos/cloudflare/cloudflared/releases/assets/827679612']
    if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest()==SHA256:
        status.write_text(json.dumps({'verified':True,'version':VERSION}),encoding='utf-8');return
    errors=[]
    for url in urls:
        try:
            request=urllib.request.Request(url,headers={'User-Agent':'Yanlu-Deployment','Accept':'application/octet-stream'})
            h=hashlib.sha256();total=0
            from pip._vendor import certifi
            context=ssl.create_default_context(cafile=certifi.where())
            with urllib.request.urlopen(request,timeout=30,context=context) as response,part.open('wb') as output:
                while chunk:=response.read(256*1024):
                    output.write(chunk);h.update(chunk);total+=len(chunk)
                    status.write_text(json.dumps({'verified':False,'bytes':total,'version':VERSION}),encoding='utf-8')
            if h.hexdigest()!=SHA256:
                raise ValueError('Official release checksum did not match.')
            os.replace(part,target)
            status.write_text(json.dumps({'verified':True,'bytes':total,'version':VERSION}),encoding='utf-8')
            return
        except Exception as error:
            errors.append(type(error).__name__+': '+str(error))
            status.write_text(json.dumps({'verified':False,'errors':errors}),encoding='utf-8')
    raise SystemExit('Official Cloudflare release could not be downloaded and verified.')
if __name__=='__main__':main()
