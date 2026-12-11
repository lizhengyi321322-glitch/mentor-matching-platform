"""研路：从公开页面还原的本地师生双向选择应用。"""
import io
import json
import os
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from functools import wraps
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, abort, flash, g, redirect, render_template, request, send_file, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash
from demo_access import preserve_access_session, register_demo_access

ROOT = Path(__file__).resolve().parent
app = Flask(__name__, instance_relative_config=True, instance_path=str(Path(os.environ.get('YANLU_INSTANCE_PATH', str(ROOT / 'instance'))).resolve()))
Path(app.instance_path).mkdir(exist_ok=True)
key_file = Path(app.instance_path) / '.session-key'
if not key_file.exists():
    key_file.write_text(secrets.token_hex(32), encoding='ascii')
app.config.update(SECRET_KEY=os.environ.get('SECRET_KEY') or key_file.read_text().strip(),
    DATABASE=os.environ.get('YANLU_DATABASE', str(Path(app.instance_path) / 'yanlu.sqlite3')),
    MAX_CONTENT_LENGTH=5 * 1024 * 1024, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax',
    DEMO_MODE=os.environ.get('YANLU_DEMO', '1') == '1',
    RESTRICTED_DEMO=os.environ.get('YANLU_RESTRICTED_DEMO', '0') == '1',
    PUBLIC_BROWSING=os.environ.get('YANLU_PUBLIC_BROWSING', '1') == '1',
    SESSION_COOKIE_SECURE=os.environ.get('YANLU_HTTPS', '0') == '1',
    DEMO_VISITOR_CODE_HASH=os.environ.get('YANLU_VISITOR_CODE_HASH', ''),
    DEMO_OWNER_CODE_HASH=os.environ.get('YANLU_OWNER_CODE_HASH', ''))
if app.config['RESTRICTED_DEMO']:
    if not app.config['DEMO_MODE'] or not all(app.config[k].startswith(('scrypt:', 'pbkdf2:')) for k in ('DEMO_VISITOR_CODE_HASH', 'DEMO_OWNER_CODE_HASH')):
        raise RuntimeError('受限演示必须开启演示模式，并配置两种访问口令的有效哈希。请先运行 scripts/configure_demo.py。')
    if not os.environ.get('SECRET_KEY') or len(os.environ['SECRET_KEY']) < 32:
        raise RuntimeError('在线演示必须配置至少 32 字符的 SECRET_KEY。')
Path(app.config['DATABASE']).parent.mkdir(parents=True, exist_ok=True)
register_demo_access(app)
BATCH_NAME = '2026 秋 · 计算机学院本科生进组试点'
DEPARTMENTS = ['计算机学院', '电子信息学院', '医学院', '材料科学学院']
TAGS = ['计算机视觉', '深度学习', '多模态学习', '自然语言处理', '大模型', '知识图谱', '强化学习', '数据挖掘']
STATUS = {'pending':'待审核', 'invited':'已邀约', 'accepted':'已确认进组', 'rejected':'已驳回',
    'withdrawn':'已撤回', 'closed':'已关闭', 'declined':'已婉拒', 'expired':'已过期',
    'active':'进行中', 'released':'已解约', 'completed':'已完成', 'open':'撮合开放',
    'frozen':'撮合已冻结', 'archived':'已归档', 'approved':'已通过', 'done':'已完成'}

def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')

def db():
    if 'db' not in g:
        g.db = sqlite3.connect(app.config['DATABASE'], timeout=20)
        g.db.row_factory = sqlite3.Row
        g.db.execute('PRAGMA foreign_keys=ON')
    return g.db

def rows(sql, args=()):
    return [dict(x) for x in db().execute(sql, args).fetchall()]

def one(sql, args=()):
    row = db().execute(sql, args).fetchone()
    return dict(row) if row else None

def execute(sql, args=()):
    return db().execute(sql, args)

@app.teardown_appcontext
def close_db(error=None):
    connection = g.pop('db', None)
    if connection is not None:
        if error is None:
            connection.commit()
        else:
            connection.rollback()
        connection.close()

def init_db():
    db().executescript('''
    CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
      role TEXT NOT NULL, password TEXT NOT NULL, email TEXT DEFAULT '', mentor_id INTEGER, profile TEXT DEFAULT '{}');
    CREATE TABLE IF NOT EXISTS mentors(id INTEGER PRIMARY KEY, data TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS applications(id INTEGER PRIMARY KEY, student_id INTEGER REFERENCES users(id),
      mentor_id INTEGER REFERENCES mentors(id), priority INTEGER, intro TEXT, adjustment INTEGER DEFAULT 0,
      status TEXT DEFAULT 'pending', reason TEXT DEFAULT '', created TEXT);
    CREATE TABLE IF NOT EXISTS invitations(id INTEGER PRIMARY KEY, student_id INTEGER REFERENCES users(id),
      mentor_id INTEGER REFERENCES mentors(id), status TEXT DEFAULT 'pending', message TEXT, expires TEXT, created TEXT);
    CREATE TABLE IF NOT EXISTS memberships(id INTEGER PRIMARY KEY, student_id INTEGER REFERENCES users(id),
      mentor_id INTEGER REFERENCES mentors(id), status TEXT DEFAULT 'active', created TEXT,
      UNIQUE(student_id, mentor_id));
    CREATE UNIQUE INDEX IF NOT EXISTS one_active_group ON memberships(student_id) WHERE status='active';
    CREATE TABLE IF NOT EXISTS notices(id INTEGER PRIMARY KEY, user_id INTEGER REFERENCES users(id), title TEXT,
      body TEXT, link TEXT, seen INTEGER DEFAULT 0, created TEXT);
    CREATE TABLE IF NOT EXISTS corrections(id INTEGER PRIMARY KEY, mentor_id INTEGER REFERENCES mentors(id),
      field TEXT, value TEXT, reason TEXT, status TEXT DEFAULT 'pending', created TEXT);
    CREATE TABLE IF NOT EXISTS intents(id INTEGER PRIMARY KEY, mentor_id INTEGER REFERENCES mentors(id),
      title TEXT, content TEXT, status TEXT DEFAULT 'published', created TEXT);
    CREATE TABLE IF NOT EXISTS records(id INTEGER PRIMARY KEY, membership_id INTEGER REFERENCES memberships(id),
      author_id INTEGER REFERENCES users(id), kind TEXT, title TEXT, content TEXT, status TEXT DEFAULT 'active', created TEXT);
    CREATE TABLE IF NOT EXISTS resets(token TEXT PRIMARY KEY, user_id INTEGER REFERENCES users(id), expires TEXT);
    CREATE TABLE IF NOT EXISTS access_attempts(client TEXT NOT NULL, attempted_at INTEGER NOT NULL);
    CREATE INDEX IF NOT EXISTS access_attempts_client ON access_attempts(client,attempted_at);
    ''')
    if one('SELECT id FROM mentors LIMIT 1'):
        return
    for m in json.loads((ROOT / 'seed.json').read_text(encoding='utf-8')):
        execute('INSERT INTO mentors VALUES (?,?)', (m['id'], json.dumps(m, ensure_ascii=False)))
        if not m['archived']:
            execute('INSERT INTO intents(mentor_id,title,content,created) VALUES (?,?,?,?)',
                (m['id'], f"{m['name']}老师 · 2026 秋本科生进组（{'、'.join(m['tags'][:2])}方向）", '\n'.join(x['title'] for x in m['topics']), now()))
    demo_users = [(1,'admin','管理员','admin',None),(2,'chen','陈明远','teacher',1),
        (8,'zhou','周慕白','teacher',7),(20,'jiang','蒋一诺','student',None),
        (9,'liming','李明','student',None),(17,'wutong','吴桐','student',None),
        (10,'demo_lin','林同学','student',None)]
    for uid, username, name, role, mid in demo_users:
        profile = dict(grade='大三', major='计算机科学与技术', interests=['计算机视觉','深度学习'],
            hours=12, courses='线性代数,概率论,机器学习', skills='Python、PyTorch、Git',
            projects='完成图像分类课程项目，能够复现基础模型。', achievements='课程项目优秀', goal='从可复现的小课题开始，逐步参与科研。')
        execute('INSERT INTO users VALUES (?,?,?,?,?,?,?,?)', (uid, username, name, role,
            generate_password_hash(secrets.token_urlsafe(32) if app.config['RESTRICTED_DEMO'] else 'Yanlu2026!'), f'{username}@example.edu.cn', mid, json.dumps(profile, ensure_ascii=False)))
    execute("INSERT INTO settings VALUES ('batch','open')")
    for sid, mid in [(9,1),(10,2)]:
        execute('INSERT INTO memberships(student_id,mentor_id,created) VALUES (?,?,?)', (sid,mid,now()))
    for priority, mid in enumerate([1,2,7],1):
        execute('INSERT INTO applications(student_id,mentor_id,priority,intro,adjustment,created) VALUES (?,?,?,?,1,?)',
            (17,mid,priority,'对课题方向感兴趣，希望从基础研究与论文复现开始学习。',now()))
    execute('INSERT INTO invitations(student_id,mentor_id,message,expires,created) VALUES (?,?,?,?,?)',
        (20,1,'欢迎参加课题组，期待与你一起开展视觉方向研究。',(datetime.now(timezone.utc)+timedelta(days=3)).isoformat(),now()))
    notify(20,'收到进组邀约','陈明远老师邀请你加入课题组，请在有效期内确认。','/student/invitations/')
    db().commit()

def notify(uid, title, body='', link='/notifications/'):
    execute('INSERT INTO notices(user_id,title,body,link,created) VALUES (?,?,?,?,?)', (uid,title,body,link,now()))

def mentor(mid):
    record = one('SELECT data FROM mentors WHERE id=?', (mid,))
    if not record:
        abort(404)
    m = json.loads(record['data'])
    used = one("SELECT COUNT(*) n FROM memberships WHERE mentor_id=? AND status='active'", (mid,))['n']
    m['remaining'] = max(0, m['quota'] - used)
    return m

def save_mentor(m):
    execute('UPDATE mentors SET data=? WHERE id=?', (json.dumps(m, ensure_ascii=False),m['id']))

def all_mentors():
    return [mentor(x['id']) for x in rows('SELECT id FROM mentors ORDER BY id DESC')]

def profile(user):
    return json.loads(user['profile'])

def match(m, p):
    interests = p.get('interests', [])
    hits = [x for x in m['tags'] if x in interests]
    gaps = [x for x in m['tags'] if x not in interests]
    requirements = m.get('requirements', {})
    import re
    hours = re.findall(r'\d+', requirements.get('每周投入','0'))
    needed = int(hours[0]) if hours else 0
    return dict(hits=hits,gaps=gaps, score=round(len(hits)/max(1,len(m['tags']))*100),
        hours=int(p.get('hours',0)) >= needed, needed=needed)

def login_required(*roles):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if not g.user:
                return redirect('/accounts/login/?next=' + request.path)
            if roles and g.user['role'] not in roles:
                abort(403, '当前账号没有此页面的操作权限。')
            return fn(*args, **kwargs)
        return wrapper
    return decorator

def batch_open():
    if g.batch != 'open':
        abort(409, '本届撮合已冻结或归档，暂不能修改志愿、邀约与进组关系。')

def active_group(uid):
    return one("SELECT * FROM memberships WHERE student_id=? AND status='active'", (uid,))

def csrf_token():
    if '_csrf' not in session:
        session['_csrf'] = secrets.token_hex(32)
    return session['_csrf']

def local_next(value, default='/'):
    value = value or ''
    parsed = urlsplit(value)
    return value if value.startswith('/') and not value.startswith('//') and '\\' not in value and not parsed.netloc and not parsed.scheme and not any(ord(c)<32 for c in value) else default

@app.before_request
def prepare_request():
    if request.endpoint in ('demo_access','demo_access_exit','health','static'):
        g.user=None
        g.batch='open'
        return
    g.user = one('SELECT * FROM users WHERE id=?', (session.get('uid',-1),))
    g.batch = one("SELECT value FROM settings WHERE key='batch'")['value']
    if request.method == 'POST':
        if not secrets.compare_digest(session.get('_csrf','_missing').encode('utf-8'), request.form.get('csrfmiddlewaretoken','').encode('utf-8')):
            abort(403, '表单已过期，请刷新后重试。')
    if app.config['RESTRICTED_DEMO'] and g.user and g.user['role']=='admin' and app.extensions['demo_access_role']()!='owner':
        abort(403, '管理员账号仅对演示负责人开放。')
    execute("UPDATE invitations SET status='expired' WHERE status='pending' AND expires<?", (now(),))
    execute("""UPDATE applications SET status='pending' WHERE status='invited'
        AND EXISTS (SELECT 1 FROM invitations i WHERE i.student_id=applications.student_id
            AND i.mentor_id=applications.mentor_id AND i.status='expired')
        AND NOT EXISTS (SELECT 1 FROM invitations i WHERE i.student_id=applications.student_id
            AND i.mentor_id=applications.mentor_id AND i.status IN ('pending','accepted'))""")

@app.context_processor
def context():
    current_user=g.get('user')
    unread = one('SELECT COUNT(*) n FROM notices WHERE user_id=? AND seen=0', (current_user['id'],))['n'] if current_user else 0
    return dict(user=current_user, batch=g.get('batch','open'), batch_name=BATCH_NAME, tags=TAGS, departments=DEPARTMENTS,
        csrf_token=csrf_token, status_label=lambda x:STATUS.get(x,x), unread=unread, demo=app.config['DEMO_MODE'],
        mentor_by_id=mentor, restricted_demo=app.config['RESTRICTED_DEMO'],
        public_browsing=app.config['RESTRICTED_DEMO'] and app.config['PUBLIC_BROWSING'],
        demo_owner=app.extensions['demo_access_role']()=='owner')

@app.route('/health')
def health():
    return {'status':'ok'}

@app.route('/')
@app.route('/mentors/')
def index():
    ms = all_mentors()
    q = request.args.get('q','').strip()
    tag = request.args.get('tag','')
    dept = request.args.get('dept','')
    selected_tag = TAGS[int(tag)-1] if tag.isdigit() and 1<=int(tag)<=len(TAGS) else ''
    selected_dept = DEPARTMENTS[int(dept)-1] if dept.isdigit() and 1<=int(dept)<=len(DEPARTMENTS) else ''
    if q:
        ms = [m for m in ms if q.casefold() in json.dumps(m, ensure_ascii=False).casefold()]
    if selected_tag:
        ms = [m for m in ms if selected_tag in m['tags']]
    if selected_dept:
        ms = [m for m in ms if selected_dept==m['department']]
    if request.args.get('available'):
        ms = [m for m in ms if m['remaining']>0 and not m['archived']]
    matches = {m['id']:match(m, profile(g.user)) for m in ms} if g.user and g.user['role']=='student' else {}
    return render_template('index.html', mentors=ms, matches=matches, q=q, tag=tag, dept=dept, selected_tag=selected_tag)

@app.route('/mentors/<int:mid>/')
def detail(mid):
    m = mentor(mid)
    matching = match(m,profile(g.user)) if g.user and g.user['role']=='student' else None
    application = one("SELECT * FROM applications WHERE student_id=? AND mentor_id=? AND status IN ('pending','invited','accepted')", (g.user['id'],mid)) if g.user else None
    return render_template('detail.html', m=m, matching=matching, application=application,
        intents=rows("SELECT * FROM intents WHERE mentor_id=? AND status='published'",(mid,)),
        grouped=active_group(g.user['id']) if g.user else None)

@app.route('/accounts/login/',methods=['GET','POST'])
def login():
    if request.method=='POST':
        if app.config['RESTRICTED_DEMO'] and not app.config['PUBLIC_BROWSING']:
            abort(403, '在线演示请通过下方预设角色进入，无需输入账号密码。')
        attempt=None
        if app.config['RESTRICTED_DEMO']:
            import hashlib, hmac, time
            key=hmac.new(app.secret_key.encode(),('account-login:'+str(request.remote_addr)).encode(),hashlib.sha256).hexdigest()
            execute('DELETE FROM access_attempts WHERE attempted_at<?',(int(time.time())-600,))
            if one('SELECT COUNT(*) n FROM access_attempts WHERE client=?',(key,))['n']>=8:
                abort(429,'登录尝试次数较多，请十分钟后再试。')
            attempt=execute('INSERT INTO access_attempts(client,attempted_at) VALUES (?,?)',(key,int(time.time()))).lastrowid
        u = one('SELECT * FROM users WHERE username=?',(request.form.get('username',''),))
        if u and len(request.form.get('password',''))<=256 and check_password_hash(u['password'],request.form.get('password','')):
            if app.config['RESTRICTED_DEMO'] and u['role']=='admin' and app.extensions['demo_access_role']()!='owner':
                flash('管理员请使用独立的管理员入口验证。','error')
                return render_template('login.html',title='登录'),403
            if attempt:
                execute('DELETE FROM access_attempts WHERE rowid=?',(attempt,))
            preserve_access_session(session); session['uid']=u['id']; session['auth_method']='password'
            return redirect(local_next(request.args.get('next'),'/dashboard/'))
        flash('用户名或密码错误。','error')
    return render_template('login.html',title='登录')

@app.post('/accounts/demo-login/')
def demo_login():
    if not app.config['DEMO_MODE']:
        abort(404)
    uid=request.form.get('user_id',type=int)
    if uid not in (1,2,8,20,9,17):
        abort(400)
    if uid==1 and app.config['RESTRICTED_DEMO'] and app.extensions['demo_access_role']()!='owner':
        abort(403, '管理员账号仅对演示负责人开放。')
    preserve_access_session(session); session['uid']=uid; session['auth_method']='owner'
    return redirect('/dashboard/')

@app.post('/accounts/logout/')
def logout():
    if app.config['RESTRICTED_DEMO'] and app.config['PUBLIC_BROWSING']:
        session.clear()
    else:
        preserve_access_session(session)
    return redirect('/')

@app.route('/accounts/register/',methods=['GET','POST'])
def register():
    if request.method=='POST':
        f=request.form
        if not all(f.get(x,'').strip() for x in ['username','real_name','email']):
            flash('请完整填写学号、姓名和邮箱。','error')
        elif len(f.get('password1',''))<8 or f.get('password1')!=f.get('password2'):
            flash('密码至少 8 位，且两次输入必须一致。','error')
        elif one('SELECT id FROM users WHERE username=?',(f['username'],)):
            flash('该学号已注册。','error')
        else:
            p=dict(grade=f.get('grade',''),major=f.get('major',''),interests=split_tags(f.get('research_interests','')),hours=0)
            cur=execute('INSERT INTO users(username,name,role,password,email,profile) VALUES (?,?,\'student\',?,?,?)',
                (f['username'].strip(),f['real_name'].strip(),generate_password_hash(f['password1']),f['email'].strip(),json.dumps(p,ensure_ascii=False)))
            session.clear(); session['uid']=cur.lastrowid
            flash('注册成功，请完善结构化简历。','success')
            return redirect('/student/profile/')
    return render_template('register.html',title='学生注册')

@app.route('/accounts/forgot/',methods=['GET','POST'])
def forgot():
    reset_link=None
    if request.method=='POST':
        u=one('SELECT * FROM users WHERE email=?',(request.form.get('email',''),))
        if u and app.config['DEMO_MODE']:
            token=secrets.token_urlsafe(32)
            execute('INSERT INTO resets VALUES (?,?,?)',(generate_password_hash(token),u['id'],(datetime.now(timezone.utc)+timedelta(minutes=20)).isoformat()))
            reset_link=f'/accounts/reset/{u["id"]}/{token}/'
        flash('本地演示不发送邮件；存在的账号可通过下方演示链接重置。' if app.config['DEMO_MODE'] else '请联系学院管理员重置密码。','info')
    return render_template('forgot.html',title='找回密码',reset_link=reset_link)

@app.route('/accounts/reset/<int:uid>/<token>/',methods=['GET','POST'])
def reset_password(uid,token):
    record=next((x for x in rows('SELECT * FROM resets WHERE user_id=? AND expires>?',(uid,now())) if check_password_hash(x['token'],token)),None)
    if not record:
        abort(400,'重置链接已失效。')
    if request.method=='POST':
        password=request.form.get('password','')
        if len(password)<8:
            flash('密码至少 8 位。','error')
        else:
            execute('UPDATE users SET password=? WHERE id=?',(generate_password_hash(password),uid))
            execute('DELETE FROM resets WHERE user_id=?',(uid,))
            flash('密码已更新，请登录。','success')
            return redirect('/accounts/login/')
    return render_template('form.html',title='设置新密码',fields=[dict(name='password',label='新密码（至少 8 位）',type='password')])

def split_tags(value):
    return list(dict.fromkeys(x.strip() for x in value.replace('，',',').split(',') if x.strip()))[:20]

def integer(value,default=0,low=0,high=10000):
    try:
        value=int(value)
    except (ValueError,TypeError):
        return default
    return min(high,max(low,value))

@app.route('/dashboard/')
@login_required()
def dashboard():
    return redirect({'student':'/student/applications/','teacher':'/teacher/','admin':'/manage/'}[g.user['role']])

@app.route('/student/profile/',methods=['GET','POST'])
@login_required('student')
def student_profile():
    p=profile(g.user)
    if request.method=='POST':
        if g.batch=='archived':
            abort(409,'本届已归档，简历只读。')
        p={key:request.form.get(key,'').strip() for key in ['grade','major','courses','skills','projects','achievements','goal']}
        p['interests']=request.form.getlist('interests')
        p['hours']=integer(request.form.get('hours'),high=168)
        execute('UPDATE users SET profile=? WHERE id=?',(json.dumps(p,ensure_ascii=False),g.user['id']))
        flash('结构化简历已保存。','success')
        return redirect('/student/profile/')
    return render_template('profile.html',p=p,title='我的简历')

@app.post('/mentors/<int:mid>/apply/')
@login_required('student')
def apply(mid):
    batch_open(); m=mentor(mid)
    if m['archived'] or m['remaining']==0 or active_group(g.user['id']):
        abort(409,'导师已归档、名额已满，或你已确认加入其他课题组。')
    pending=rows("SELECT * FROM applications WHERE student_id=? AND status IN ('pending','invited') ORDER BY priority",(g.user['id'],))
    if len(pending)>=3 or any(a['mentor_id']==mid for a in pending):
        abort(409,'最多填写 3 个平行志愿，且同一导师不能重复提交。')
    intro=request.form.get('intro','').strip()
    if len(intro)<20:
        abort(400,'自我介绍至少填写 20 字。')
    execute('INSERT INTO applications(student_id,mentor_id,priority,intro,adjustment,created) VALUES (?,?,?,?,?,?)',
        (g.user['id'],mid,len(pending)+1,intro,int(bool(request.form.get('adjustment'))),now()))
    owner=one('SELECT id FROM users WHERE mentor_id=? AND role=\'teacher\'',(mid,))
    if owner:
        notify(owner['id'],'收到新志愿',g.user['name']+'提交了进组志愿。','/teacher/applications/')
    flash('志愿提交成功。','success')
    return redirect('/student/applications/')

@app.route('/student/applications/')
@login_required('student')
def applications():
    return render_template('applications.html',title='我的志愿',applications=rows('SELECT * FROM applications WHERE student_id=? ORDER BY priority,id DESC',(g.user['id'],)),group=active_group(g.user['id']))

@app.post('/student/applications/<int:aid>/<action>/')
@login_required('student')
def application_action(aid,action):
    batch_open()
    a=one('SELECT * FROM applications WHERE id=? AND student_id=?',(aid,g.user['id']))
    if not a:
        abort(404)
    if a['status'] not in ['pending','invited']:
        abort(409,'该志愿当前不可修改。')
    if action=='withdraw':
        execute("UPDATE applications SET status='withdrawn' WHERE id=?",(aid,))
        execute("UPDATE invitations SET status='closed' WHERE student_id=? AND mentor_id=? AND status='pending'",(g.user['id'],a['mentor_id']))
    elif action=='up':
        other=one("SELECT * FROM applications WHERE student_id=? AND status IN ('pending','invited') AND priority<? ORDER BY priority DESC LIMIT 1",(g.user['id'],a['priority']))
        if other:
            execute('UPDATE applications SET priority=? WHERE id=?',(other['priority'],aid))
            execute('UPDATE applications SET priority=? WHERE id=?',(a['priority'],other['id']))
    elif action=='adjust':
        execute('UPDATE applications SET adjustment=? WHERE id=?',(1-a['adjustment'],aid))
    else:
        abort(404)
    for rank,item in enumerate(rows("SELECT id FROM applications WHERE student_id=? AND status IN ('pending','invited') ORDER BY priority",(g.user['id'],)),1):
        execute('UPDATE applications SET priority=? WHERE id=?',(rank,item['id']))
    flash('志愿已更新。','success')
    return redirect('/student/applications/')

@app.route('/student/invitations/')
@login_required('student')
def invitations():
    return render_template('invitations.html',title='我的邀约',invitations=rows('SELECT * FROM invitations WHERE student_id=? ORDER BY id DESC',(g.user['id'],)))

@app.post('/student/invitations/<int:iid>/<action>/')
@login_required('student')
def invitation_action(iid,action):
    batch_open()
    db().commit(); execute('BEGIN IMMEDIATE')
    inv=one('SELECT * FROM invitations WHERE id=? AND student_id=?',(iid,g.user['id']))
    if not inv:
        abort(404)
    if inv['status']!='pending' or inv['expires']<now():
        abort(409,'邀约已处理或已过期。')
    if action=='accept':
        m=mentor(inv['mentor_id'])
        if active_group(g.user['id']) or m['remaining']<1 or m['archived']:
            abort(409,'你已进组，或该导师名额已满。')
        execute("INSERT INTO memberships(student_id,mentor_id,created) VALUES (?,?,?) ON CONFLICT(student_id,mentor_id) DO UPDATE SET status='active',created=excluded.created",(g.user['id'],m['id'],now()))
        execute("UPDATE invitations SET status='accepted' WHERE id=?",(iid,))
        execute("UPDATE invitations SET status='closed' WHERE student_id=? AND id<>? AND status='pending'",(g.user['id'],iid))
        execute("UPDATE applications SET status=CASE WHEN mentor_id=? THEN 'accepted' ELSE 'closed' END WHERE student_id=? AND status IN ('pending','invited')",(m['id'],g.user['id']))
        owner=one("SELECT id FROM users WHERE mentor_id=? AND role='teacher'",(m['id'],))
        if owner:
            notify(owner['id'],'学生已确认进组',g.user['name']+'已接受邀约。','/group/')
        flash('已确认进组，其他未完成的志愿和邀约已自动关闭。','success')
        return redirect('/group/')
    if action!='decline':
        abort(404)
    execute("UPDATE invitations SET status='declined' WHERE id=?",(iid,))
    execute("UPDATE applications SET status='rejected',reason='学生婉拒邀约' WHERE student_id=? AND mentor_id=? AND status='invited'",(g.user['id'],inv['mentor_id']))
    flash('已婉拒邀约。','success')
    return redirect('/student/invitations/')

@app.route('/teacher/')
@app.route('/teacher/applications/')
@login_required('teacher')
def teacher():
    mid=g.user['mentor_id']
    candidates=rows("SELECT a.*,u.name,u.profile FROM applications a JOIN users u ON a.student_id=u.id WHERE a.mentor_id=? ORDER BY a.priority,a.id",(mid,))
    for c in candidates:
        c['profile']=json.loads(c['profile'])
        c['matching']=match(mentor(mid),c['profile'])
    return render_template('teacher.html',title='导师工作台',m=mentor(mid),candidates=candidates,
        intents=rows('SELECT * FROM intents WHERE mentor_id=? ORDER BY id DESC',(mid,)),
        sent=rows('SELECT i.*,u.name FROM invitations i JOIN users u ON i.student_id=u.id WHERE i.mentor_id=? ORDER BY i.id DESC',(mid,)),
        corrections=rows('SELECT * FROM corrections WHERE mentor_id=? ORDER BY id DESC',(mid,)))

@app.post('/teacher/claim/')
@login_required('teacher')
def claim():
    batch_open(); m=mentor(g.user['mentor_id'])
    m['claim']='已认领'; save_mentor(m)
    flash('已认领导师档案，现在可以发布招生意向。','success')
    return redirect('/teacher/')

@app.post('/teacher/correction/')
@login_required('teacher')
def correction():
    batch_open()
    field=request.form.get('field','')
    if field not in ['bio','lab','title','quota'] or not request.form.get('value','').strip():
        abort(400,'请选择可修改字段并填写建议值。')
    execute('INSERT INTO corrections(mentor_id,field,value,reason,created) VALUES (?,?,?,?,?)',
        (g.user['mentor_id'],field,request.form['value'].strip(),request.form.get('reason',''),now()))
    notify(1,'收到档案纠错',g.user['name']+'提交了纠错申请。','/manage/')
    flash('纠错建议已提交，等待管理员审核。','success')
    return redirect('/teacher/')

@app.route('/teacher/intents/new/',methods=['GET','POST'])
@app.route('/teacher/intents/<int:intent_id>/edit/',methods=['GET','POST'])
@login_required('teacher')
def intent_edit(intent_id=None):
    intent=one('SELECT * FROM intents WHERE id=? AND mentor_id=?',(intent_id,g.user['mentor_id'])) if intent_id else {}
    if intent_id and not intent:
        abort(404)
    if request.method=='POST':
        batch_open()
        if mentor(g.user['mentor_id'])['claim']!='已认领':
            abort(409,'请先认领档案。')
        title=request.form.get('title','').strip()
        if not title:
            abort(400,'请填写招生标题。')
        values=(title,request.form.get('content',''), 'draft' if request.form.get('action')=='draft' else 'published')
        if intent_id:
            execute('UPDATE intents SET title=?,content=?,status=? WHERE id=?',(*values,intent_id))
        else:
            execute('INSERT INTO intents(title,content,status,mentor_id,created) VALUES (?,?,?,?,?)',(*values,g.user['mentor_id'],now()))
        flash('招生意向已保存。','success')
        return redirect('/teacher/')
    return render_template('form.html',title='编辑招生意向',fields=[dict(name='title',label='招生标题',value=intent.get('title','')),dict(name='content',label='课题与培养说明',type='textarea',value=intent.get('content',''))],draft=True)

@app.post('/teacher/applications/<int:aid>/<action>/')
@login_required('teacher')
def teacher_review(aid,action):
    batch_open()
    a=one('SELECT * FROM applications WHERE id=? AND mentor_id=?',(aid,g.user['mentor_id']))
    if not a:
        abort(404)
    if a['status']!='pending':
        abort(409,'该志愿已处理。')
    if action=='reject':
        reason=request.form.get('reason','').strip()
        if not reason:
            abort(400,'请填写驳回理由。')
        execute("UPDATE applications SET status='rejected',reason=? WHERE id=?",(reason,aid))
        notify(a['student_id'],'志愿审核结果',g.user['name']+'老师未接收本次志愿：'+reason,'/student/applications/')
    elif action=='invite':
        m=mentor(g.user['mentor_id'])
        if m['remaining']<1 or m['claim']!='已认领' or active_group(a['student_id']):
            abort(409,'请确认档案已认领、仍有名额且该学生尚未进组。')
        higher=one("SELECT id FROM applications WHERE student_id=? AND priority<? AND status IN ('pending','invited')",(a['student_id'],a['priority']))
        if higher and not a['adjustment']:
            abort(409,'学生未同意调剂，须等待更高顺位志愿处理。')
        if one("SELECT id FROM invitations WHERE student_id=? AND mentor_id=? AND status='pending'",(a['student_id'],m['id'])):
            abort(409,'已有有效邀约。')
        days=integer(request.form.get('days'),3,1,14)
        execute('INSERT INTO invitations(student_id,mentor_id,message,expires,created) VALUES (?,?,?,?,?)',
            (a['student_id'],m['id'],request.form.get('message','欢迎加入课题组。'),(datetime.now(timezone.utc)+timedelta(days=days)).isoformat(),now()))
        execute("UPDATE applications SET status='invited' WHERE id=?",(aid,))
        notify(a['student_id'],'收到进组邀约',g.user['name']+'老师邀请你加入课题组。','/student/invitations/')
    else:
        abort(404)
    flash('处理结果已保存并通知学生。','success')
    return redirect('/teacher/')

@app.route('/notifications/',methods=['GET','POST'])
@login_required()
def notifications():
    if request.method=='POST':
        execute('UPDATE notices SET seen=1 WHERE user_id=?',(g.user['id'],))
        return redirect('/notifications/')
    return render_template('notifications.html',title='消息通知',notices=rows('SELECT * FROM notices WHERE user_id=? ORDER BY id DESC',(g.user['id'],)))

@app.route('/group/')
@login_required('student','teacher')
def group():
    groups=rows('SELECT m.*,u.name,u.profile FROM memberships m JOIN users u ON m.student_id=u.id WHERE '+('m.student_id=?' if g.user['role']=='student' else 'm.mentor_id=?')+' ORDER BY m.id DESC',
        (g.user['id'] if g.user['role']=='student' else g.user['mentor_id'],))
    for member in groups:
        member['records']=rows('SELECT r.*,u.name FROM records r JOIN users u ON r.author_id=u.id WHERE membership_id=? ORDER BY r.id DESC',(member['id'],))
    return render_template('group.html',title='进组之后',groups=groups)

@app.post('/group/<int:gid>/record/')
@login_required('student','teacher')
def group_record(gid):
    membership=one('SELECT * FROM memberships WHERE id=?',(gid,))
    if not membership or (g.user['role']=='student' and membership['student_id']!=g.user['id']) or (g.user['role']=='teacher' and membership['mentor_id']!=g.user['mentor_id']):
        abort(403)
    if g.batch=='archived' or membership['status']!='active':
        abort(409,'已归档或已结束的进组关系不可修改。')
    kind=request.form.get('kind','report')
    if kind not in ['task','report','review'] or (kind=='task' and g.user['role']!='teacher'):
        abort(403)
    content=request.form.get('content','').strip()
    if not content:
        abort(400,'请填写内容。')
    execute('INSERT INTO records(membership_id,author_id,kind,title,content,created) VALUES (?,?,?,?,?,?)',
        (gid,g.user['id'],kind,request.form.get('title','阶段记录'),content,now()))
    target=membership['student_id'] if g.user['role']=='teacher' else one("SELECT id FROM users WHERE mentor_id=? AND role='teacher'",(membership['mentor_id'],))
    if isinstance(target,dict):
        target=target['id']
    if target:
        notify(target,'课题组有新记录',g.user['name']+'更新了任务、周报或反馈。','/group/')
    flash('记录已保存。','success')
    return redirect('/group/')

@app.post('/group/<int:gid>/release/')
@login_required('teacher')
def group_release(gid):
    batch_open()
    member=one('SELECT * FROM memberships WHERE id=? AND mentor_id=?',(gid,g.user['mentor_id']))
    if not member:
        abort(404)
    execute("UPDATE memberships SET status='released' WHERE id=?",(gid,))
    notify(member['student_id'],'进组关系已结束','导师已结束本次进组关系，名额已释放。','/group/')
    flash('进组关系已结束，名额已释放。','success')
    return redirect('/group/')

@app.route('/manage/')
@login_required('admin')
def manage():
    stats=dict(mentors=len(all_mentors()),students=one("SELECT COUNT(*) n FROM users WHERE role='student'")['n'],
        applications=one("SELECT COUNT(*) n FROM applications WHERE status IN ('pending','invited')")['n'],
        joined=one("SELECT COUNT(*) n FROM memberships WHERE status='active'")['n'])
    corrections=rows('SELECT * FROM corrections ORDER BY id DESC')
    return render_template('manage.html',title='本届管理看板',stats=stats,mentors=all_mentors(),corrections=corrections)

@app.post('/manage/batch/')
@login_required('admin')
def batch_change():
    state=request.form.get('state')
    if state not in ['open','frozen','archived']:
        abort(400)
    if g.batch=='archived':
        abort(409,'本届已归档，只读。新批次需另建档案。')
    if state=='archived' and g.batch!='frozen':
        abort(409,'请先冻结撮合，再归档本届。')
    execute("UPDATE settings SET value=? WHERE key='batch'",(state,))
    if state=='archived':
        execute("UPDATE invitations SET status='closed' WHERE status='pending'")
        execute("UPDATE applications SET status='closed' WHERE status IN ('pending','invited')")
    flash('批次状态已更新。','success')
    return redirect('/manage/')

@app.post('/manage/corrections/<int:cid>/<action>/')
@login_required('admin')
def correction_review(cid,action):
    if g.batch=='archived':
        abort(409,'归档批次不可审核修改。')
    c=one("SELECT * FROM corrections WHERE id=? AND status='pending'",(cid,))
    if not c:
        abort(404)
    if action not in ['approve','reject']:
        abort(404)
    if action=='approve':
        m=mentor(c['mentor_id'])
        if c['field']=='quota':
            value=integer(c['value'],default=-1)
            used=m['quota']-m['remaining']
            if value<used:
                abort(409,'名额不能少于已确认进组人数。')
        else:
            value=c['value']
        m[c['field']]=value; save_mentor(m)
    execute('UPDATE corrections SET status=? WHERE id=?',('approved' if action=='approve' else 'rejected',cid))
    flash('纠错审核已保存。','success')
    return redirect('/manage/')

@app.get('/manage/export.xlsx')
@app.get('/manage/template.xlsx')
@login_required('admin')
def export_xlsx():
    from openpyxl import Workbook
    wb=Workbook(); ws=wb.active; ws.title='导师档案'
    ws.append(['姓名','职称','院系','实验室','研究方向','招生名额','研究简介'])
    for m in all_mentors() if request.path.endswith('export.xlsx') else [mentor(1)]:
        ws.append([m['name'],m['title'],m['department'],m['lab'],','.join(m['tags']),m['quota'],m['bio']])
    for row in ws:
        for cell in row:
            if isinstance(cell.value,str) and cell.value.startswith(('=','+','-','@')):
                cell.value="'"+cell.value
    ws.freeze_panes='A2'
    for col in ['A','B','C','D','E','F','G']:
        ws.column_dimensions[col].width=26 if col!='G' else 80
    buffer=io.BytesIO(); wb.save(buffer); buffer.seek(0)
    return send_file(buffer,as_attachment=True,download_name='研路导师档案.xlsx',mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

@app.post('/manage/import/')
@login_required('admin')
def import_xlsx():
    batch_open()
    from openpyxl import load_workbook
    file=request.files.get('file')
    if not file or not file.filename.lower().endswith('.xlsx'):
        abort(400,'请选择 .xlsx 格式的导师档案。')
    try:
        data=list(load_workbook(io.BytesIO(file.read()),read_only=True,data_only=True).active.values)
        expected=['姓名','职称','院系','实验室','研究方向','招生名额','研究简介']
        if not data or list(data[0][:7])!=expected:
            raise ValueError('列名不匹配，请使用下载的模板。')
        if len(data)>1001:
            raise ValueError('单次最多导入 1000 位导师。')
        prepared=[]
        next_id=one('SELECT COALESCE(MAX(id),0)+1 n FROM mentors')['n']
        for row in data[1:]:
            if not any(row):
                continue
            if len(row)<7 or not row[0] or not row[2]:
                raise ValueError('姓名和院系不能为空。')
            quota=int(row[5])
            if quota<0 or quota>1000:
                raise ValueError('招生名额须为 0–1000 的整数。')
            name=str(row[0]).strip()
            if any(m['name']==name and m['department']==str(row[2]) for m in all_mentors()):
                raise ValueError(f'{name} 已存在，请通过纠错流程更新。')
            if any(m['name']==name and m['department']==str(row[2]) for m in prepared):
                raise ValueError(f'文件中存在重复导师：{name}。')
            m=dict(id=next_id+len(prepared),name=name,title=str(row[1] or ''),department=str(row[2]),lab=str(row[3] or ''),
                tags=split_tags(str(row[4] or '')),quota=quota,remaining=quota,bio=str(row[6] or ''),
                color='#DBEAFE',claim='待认领',topics=[],publications=[],requirements={},alumni='',size='0',archived=False)
            prepared.append(m)
    except Exception as error:
        abort(400,'导入未写入：'+str(error))
    for m in prepared:
        execute('INSERT INTO mentors VALUES (?,?)',(m['id'],json.dumps(m,ensure_ascii=False)))
    flash(f'成功导入 {len(prepared)} 位导师。','success')
    return redirect('/manage/')

@app.errorhandler(400)
@app.errorhandler(403)
@app.errorhandler(404)
@app.errorhandler(405)
@app.errorhandler(409)
@app.errorhandler(413)
@app.errorhandler(429)
def error_page(error):
    # Failed transactions never leave partial writes behind.
    db().rollback()
    return render_template('error.html',error=error,title='操作提示'),error.code

with app.app_context():
    init_db()

if __name__=='__main__':
    app.run(host='127.0.0.1',port=int(os.environ.get('PORT','3000')),debug=False)
