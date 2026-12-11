"""Generate a deployment .env and private access codes without printing secrets."""
import argparse
import os
import re
import secrets
from pathlib import Path

from werkzeug.security import generate_password_hash

ROOT=Path(__file__).resolve().parent.parent

def configure(domain, local=False):
    if not re.fullmatch(r'[a-zA-Z0-9](?:[a-zA-Z0-9.-]{0,251}[a-zA-Z0-9])?', domain):
        raise ValueError('请填写域名，不要包含 https://、路径或端口。')
    path=ROOT/'.env'
    if path.exists():
        raise FileExistsError('.env 已存在，为避免替换访问口令，未覆盖。请先备份并改名现有配置。')
    visitor=secrets.token_urlsafe(18)
    owner=secrets.token_urlsafe(24)
    values=dict(DEMO_DOMAIN=domain, SECRET_KEY=secrets.token_hex(32),
        YANLU_VISITOR_CODE_HASH=generate_password_hash(visitor), YANLU_OWNER_CODE_HASH=generate_password_hash(owner))
    if local:
        values.update(YANLU_RESTRICTED_DEMO='1',YANLU_DEMO='1',YANLU_ALLOW_LOCAL_HTTP='1',
            YANLU_INSTANCE_PATH=str(ROOT/'instance'/'restricted-demo'),PORT='3001')
    content='\n'.join(f"{k}='{v}'" for k,v in values.items())+'\n'
    path.write_text(content,encoding='utf-8')
    private=ROOT/'instance'/'deployment-access.txt'
    private.parent.mkdir(exist_ok=True)
    private.write_text(f'研路 · 受限演示访问资料（请勿公开或打包）\n\n'
        f'访问地址：{"http://127.0.0.1:3001" if local else "https://"+domain}\n'
        f'访客口令：{visitor}\n负责人口令：{owner}\n\n'
        '向老师分享访问地址与访客口令即可。负责人口令只由你保管，可进入管理员。\n'
        '使用独立的虚构资料库，体验记录由访客共享。退出访问或 8 小时后需要重新输入。\n',encoding='utf-8')
    if os.name!='nt':
        path.chmod(0o600); private.chmod(0o600)
    print('已生成 .env 和 instance/deployment-access.txt（未在终端输出口令）。')
    return path

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--domain',default='localhost')
    parser.add_argument('--local',action='store_true',help='Prepare an isolated local preview on port 3001.')
    args=parser.parse_args()
    configure(args.domain,args.local)
