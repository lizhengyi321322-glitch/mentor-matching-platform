"""Provision passwords for the five pre-existing synthetic demo accounts only."""
import argparse
import json
import os
from pathlib import Path
import secrets
import sqlite3
from contextlib import closing
from werkzeug.security import check_password_hash, generate_password_hash

ROOT=Path(__file__).resolve().parent.parent
ALLOWED={'chen':'teacher','zhou':'teacher','jiang':'student','liming':'student','wutong':'student'}

def provision(database, directory):
    directory=Path(directory)
    directory.mkdir(parents=True,exist_ok=True)
    credential_file=directory/'login-accounts.json'
    with closing(sqlite3.connect(database,timeout=30)) as connection:
        connection.row_factory=sqlite3.Row
        if credential_file.exists():
            accounts=json.loads(credential_file.read_text(encoding='utf-8'))['accounts']
            if {a['username'] for a in accounts}!=set(ALLOWED):
                raise ValueError('Unexpected account list; refusing to overwrite credentials.')
            for account in accounts:
                user=connection.execute('SELECT * FROM users WHERE username=?',(account['username'],)).fetchone()
                if not user or user['role']!=ALLOWED[account['username']] or not check_password_hash(user['password'],account['password']):
                    raise ValueError('Saved credentials do not match the database; restore or inspect before proceeding.')
            print('Existing synthetic demo login credentials verified.')
            return accounts
        accounts=[]
        connection.execute('BEGIN IMMEDIATE')
        try:
            for username,role in ALLOWED.items():
                user=connection.execute('SELECT * FROM users WHERE username=?',(username,)).fetchone()
                if not user or user['role']!=role:
                    raise ValueError('The expected synthetic demo account does not exist: '+username)
                password=secrets.token_urlsafe(14)
                accounts.append(dict(username=username,name=user['name'],role=role,password=password))
                connection.execute('UPDATE users SET password=? WHERE id=?',(generate_password_hash(password),user['id']))
            temporary=credential_file.with_suffix('.pending.json')
            temporary.write_text(json.dumps({'accounts':accounts},ensure_ascii=False,indent=2),encoding='utf-8')
            if os.name!='nt':temporary.chmod(0o600)
            connection.commit()
            os.replace(temporary,credential_file)
        except Exception:
            connection.rollback()
            raise
    url=(directory/'public-url.txt').read_text(encoding='ascii').strip() if (directory/'public-url.txt').exists() else '网站当前地址'
    lines=['研路 · 学生和导师演示账号（由负责人保管）','',f'公开浏览：{url}',f'账号登录：{url}/accounts/login/','',
        '首页与导师资料无需口令；操作需要账号登录。账号对应共享虚构资料，请勿录入真实个人信息。','']
    for account in accounts:
        lines.extend([f"{account['name']} · {'导师' if account['role']=='teacher' else '学生'}",f"用户名：{account['username']}",f"密码：{account['password']}",''])
    lines.extend(['管理员继续使用独立负责人口令。','此文件不包含管理员口令。'])
    text_file=directory/'login-accounts.txt'
    text_file.write_text('\n'.join(lines)+'\n',encoding='utf-8')
    if os.name!='nt':text_file.chmod(0o600)
    print('Synthetic student/teacher login credentials saved privately; no passwords printed.')
    return accounts

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database',default=str(ROOT/'instance'/'restricted-demo'/'yanlu.sqlite3'))
    args=parser.parse_args()
    provision(args.database,ROOT/'instance')
