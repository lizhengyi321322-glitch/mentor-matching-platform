"""Shared-code access for a small, private, synthetic-data demonstration."""
import hashlib
import hmac
import secrets
import sqlite3
import time

from flask import abort, make_response, redirect, render_template, request, session
from werkzeug.security import check_password_hash


def register_demo_access(app):
    def grant_fingerprint(role):
        configured = app.config['DEMO_OWNER_CODE_HASH' if role == 'owner' else 'DEMO_VISITOR_CODE_HASH']
        return hmac.new(app.secret_key.encode(), configured.encode(), hashlib.sha256).hexdigest()

    def access_role():
        if not app.config['RESTRICTED_DEMO']:
            return None
        role = session.get('demo_access_role')
        if role not in ('visitor', 'owner'):
            return None
        expires = session.get('demo_access_expires', 0)
        if not isinstance(expires, (float, int)) or expires <= time.time():
            return None
        if not hmac.compare_digest(session.get('demo_access_version', ''), grant_fingerprint(role)):
            return None
        return role

    app.extensions['demo_access_role'] = access_role

    def gate_csrf():
        session.setdefault('_csrf', secrets.token_hex(32))
        return session['_csrf']

    def valid_csrf():
        return hmac.compare_digest(session.get('_csrf', '_missing').encode('utf-8'), request.form.get('csrfmiddlewaretoken', '').encode('utf-8'))

    @app.before_request
    def protect_demo():
        if not app.config['RESTRICTED_DEMO']:
            return None
        if request.endpoint == 'health' and request.method in ('GET', 'HEAD'):
            return None
        if request.endpoint in ('demo_access', 'demo_access_exit') or request.endpoint == 'static':
            return None
        if app.config['PUBLIC_BROWSING']:
            role=access_role()
            # Retire old role-switch sessions when transitioning to password login.
            if session.get('auth_method') not in ('password','owner') or (session.get('auth_method')=='owner' and role!='owner'):
                session.pop('uid',None)
            if request.path.startswith('/manage') and role!='owner':
                if request.method in ('GET','HEAD'):
                    return redirect('/demo/access/',code=303)
                return render_template('access.html',token=gate_csrf(),error='管理操作需要独立的管理员验证。'),403
            if request.endpoint=='demo_login' and role!='owner':
                return render_template('access.html',token=gate_csrf(),error='请通过账号密码登录；管理员入口单独保护。'),403
            if request.endpoint in ('register','forgot','reset_password'):
                abort(403,'演示账号由负责人提供，请联系负责人获取账号。')
            if request.endpoint not in ('index','detail','login',None) and not session.get('uid'):
                return redirect('/accounts/login/',code=303)
            return None
        if not access_role():
            # Keep the gate's CSRF token: a browser may request an unknown icon
            # between rendering the access form and submitting it.
            for key in ('uid', 'demo_access_role', 'demo_access_expires', 'demo_access_version'):
                if key in session:
                    session.pop(key)
            # Never replay an intercepted POST after the gate.
            return redirect('/demo/access/', code=303)
        if access_role() != 'owner' and request.path.startswith('/manage'):
            return render_template('access.html', token=gate_csrf(), error='此功能仅对演示负责人开放。', owner_required=True), 403
        if request.endpoint in ('register', 'forgot', 'reset_password'):
            return render_template('access.html', token=gate_csrf(), error='请使用预设演示账号体验；此演示不开放真实账号注册和密码找回。'), 403
        return None

    @app.route('/demo/access/', methods=['GET', 'POST'])
    def demo_access():
        if not app.config['RESTRICTED_DEMO']:
            return redirect('/')
        error = None
        status = 200
        if request.method == 'POST':
            if not valid_csrf():
                return render_template('access.html', token=gate_csrf(), error='页面已过期，请刷新后重新输入。'), 400
            # The deployment has one trusted proxy; never consume forwarded headers here.
            client = request.remote_addr or 'unknown'
            key = hmac.new(app.secret_key.encode(), client.encode(), hashlib.sha256).hexdigest()
            instant = int(time.time())
            connection = sqlite3.connect(app.config['DATABASE'], timeout=20)
            try:
                connection.execute('BEGIN IMMEDIATE')
                connection.execute('DELETE FROM access_attempts WHERE attempted_at<?', (instant - 600,))
                failures = connection.execute('SELECT COUNT(*) FROM access_attempts WHERE client=?', (key,)).fetchone()[0]
                if failures >= 8:
                    connection.commit()
                    response = make_response(render_template('access.html', token=gate_csrf(), error='尝试次数较多，请十分钟后再试。'), 429)
                    response.headers['Retry-After'] = '600'
                    return response
                # Record before password verification, preventing parallel guesses.
                attempt = connection.execute('INSERT INTO access_attempts(client,attempted_at) VALUES (?,?)', (key, instant)).lastrowid
                connection.commit()
                code = request.form.get('access_code', '')
                role = None
                if len(code) <= 256:
                    if check_password_hash(app.config['DEMO_OWNER_CODE_HASH'], code):
                        role = 'owner'
                    elif not app.config['PUBLIC_BROWSING'] and check_password_hash(app.config['DEMO_VISITOR_CODE_HASH'], code):
                        role = 'visitor'
                if role:
                    connection.execute('DELETE FROM access_attempts WHERE rowid=?', (attempt,))
                    connection.commit()
                    session.clear()
                    session['demo_access_role'] = role
                    session['demo_access_expires'] = time.time() + 8 * 3600
                    session['demo_access_version'] = grant_fingerprint(role)
                    if app.config['PUBLIC_BROWSING']:
                        session['uid']=1
                        session['auth_method']='owner'
                        return redirect('/manage/',code=303)
                    return redirect('/accounts/login/', code=303)
                error = '访问口令不正确，请重新输入。'
                status = 401
            finally:
                connection.close()
        return render_template('access.html', token=gate_csrf(), error=error), status

    @app.post('/demo/access/exit/')
    def demo_access_exit():
        if not valid_csrf():
            return render_template('access.html', token=gate_csrf(), error='页面已过期，请刷新后重试。'), 400
        session.clear()
        return redirect('/' if app.config['PUBLIC_BROWSING'] else '/demo/access/', code=303)

    @app.after_request
    def demo_headers(response):
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Referrer-Policy'] = 'same-origin'
        if app.config['RESTRICTED_DEMO']:
            response.headers['X-Robots-Tag'] = 'noindex, nofollow, noarchive'
            response.headers['Cache-Control'] = 'no-store'
            response.headers['Content-Security-Policy'] = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
            if request.is_secure:
                response.headers['Strict-Transport-Security'] = 'max-age=31536000'
        return response


def preserve_access_session(session):
    """Keep the gate grant when signing in, signing out, or switching demo roles."""
    grant = {k: session[k] for k in ('demo_access_role', 'demo_access_expires', 'demo_access_version') if k in session}
    session.clear()
    session.update(grant)
