"""Run the private local preview with secrets loaded from the generated .env."""
import os
import runpy
import sys
import argparse
from pathlib import Path

ROOT=Path(__file__).resolve().parent.parent
path=ROOT/'.env'
if not path.exists():
    raise SystemExit('请先运行 python scripts/configure_demo.py --local')
for line in path.read_text(encoding='utf-8').splitlines():
    if not line or line.startswith('#'):
        continue
    key,value=line.split('=',1)
    os.environ[key]=value.strip().strip("'")
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--https-proxy',action='store_true',help='Use only with a HTTPS tunnel or reverse proxy on this machine.')
parser.add_argument('--port',type=int,help='Override the preview port without changing the saved configuration.')
args=parser.parse_args()
if args.port:
    if not 1<=args.port<=65535:
        parser.error('Port must be between 1 and 65535.')
    os.environ['PORT']=str(args.port)
if args.https_proxy:
    os.environ['YANLU_HTTPS']='1'
    os.environ['YANLU_TRUST_PROXY']='1'
else:
    os.environ['YANLU_HTTPS']='0'
    os.environ['YANLU_TRUST_PROXY']='0'
    os.environ['YANLU_ALLOW_LOCAL_HTTP']='1'
sys.path.insert(0,str(ROOT))
runpy.run_path(str(ROOT/'serve.py'),run_name='__main__')
