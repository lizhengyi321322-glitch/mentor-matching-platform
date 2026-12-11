import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path

from werkzeug.security import generate_password_hash
from app import app, db, init_db
from scripts.backup_demo import backup


class PrivateDemoTests(unittest.TestCase):
    def setUp(self):
        self.original=dict(app.config)
        self.temp=tempfile.TemporaryDirectory()
        app.config.update(TESTING=True, DATABASE=str(Path(self.temp.name)/'private.sqlite3'),
            RESTRICTED_DEMO=True,PUBLIC_BROWSING=False,DEMO_MODE=True,SESSION_COOKIE_SECURE=False,
            DEMO_VISITOR_CODE_HASH=generate_password_hash('visitor-example',method='pbkdf2:sha256:1000'),
            DEMO_OWNER_CODE_HASH=generate_password_hash('owner-example',method='pbkdf2:sha256:1000'))
        with app.app_context():
            init_db()
        self.client=app.test_client()

    def tearDown(self):
        app.config.clear();app.config.update(self.original)
        self.temp.cleanup()

    def post(self,path,data=None,client=None):
        client=client or self.client
        with client.session_transaction() as sess:
            sess.setdefault('_csrf','test-csrf')
            token=sess['_csrf']
        return client.post(path,data={'csrfmiddlewaretoken':token,**(data or {})})

    def enter(self,code='visitor-example'):
        self.client.get('/demo/access/')
        response=self.post('/demo/access/',{'access_code':code})
        self.assertEqual(response.status_code,303,response.text)

    def test_gate_protects_pages_and_direct_form_posts(self):
        for path in ['/','/mentors/1/','/accounts/login/','/manage/','/manage/export.xlsx','/notifications/']:
            response=self.client.get(path)
            self.assertEqual(response.status_code,303,path)
            self.assertEqual(response.location,'/demo/access/')
        self.assertEqual(self.post('/accounts/demo-login/',{'user_id':'1'}).status_code,303)
        self.assertEqual(self.client.get('/health').status_code,200)
        self.assertEqual(self.client.get('/demo/access/').status_code,200)
        response=self.client.get('/static/css/style.css')
        self.assertEqual(response.status_code,200)
        response.close()

    def test_visitor_can_switch_student_teacher_but_not_admin(self):
        self.enter()
        login=self.client.get('/accounts/login/').text
        self.assertNotIn('value="1"',login)
        self.assertNotIn('name="password"',login)
        for uid,path in [('17','/student/applications/'),('2','/teacher/')]:
            self.assertEqual(self.post('/accounts/demo-login/',{'user_id':uid}).status_code,302)
            self.assertEqual(self.client.get(path).status_code,200)
        self.assertEqual(self.post('/accounts/demo-login/',{'user_id':'1'}).status_code,403)
        self.assertEqual(self.client.get('/manage/').status_code,403)
        self.assertEqual(self.post('/accounts/login/',{'username':'admin','password':'Yanlu2026!'}).status_code,403)
        for path in ['/accounts/register/','/accounts/forgot/','/accounts/reset/1/x/']:
            self.assertEqual(self.client.get(path).status_code,403)
        self.post('/accounts/logout/')
        self.assertEqual(self.client.get('/accounts/login/').status_code,200)

    def test_owner_can_use_admin_and_gate_exit_revokes_access(self):
        self.enter('owner-example')
        self.assertIn('value="1"',self.client.get('/accounts/login/').text)
        self.assertEqual(self.post('/accounts/demo-login/',{'user_id':'1'}).status_code,302)
        self.assertEqual(self.client.get('/manage/').status_code,200)
        self.assertEqual(self.post('/demo/access/exit/').status_code,303)
        self.assertEqual(self.client.get('/manage/').status_code,303)

    def test_expiry_and_rotated_code_invalidate_existing_grants(self):
        self.enter()
        with self.client.session_transaction() as sess:
            sess['demo_access_expires']=time.time()-1
        self.assertEqual(self.client.get('/').status_code,303)
        self.enter()
        app.config['DEMO_VISITOR_CODE_HASH']=generate_password_hash('changed-code')
        self.assertEqual(self.client.get('/').status_code,303)

    def test_gate_csrf_rate_limit_and_forwarded_headers(self):
        self.client.get('/demo/access/')
        self.assertEqual(self.client.post('/demo/access/',data={'access_code':'visitor-example'}).status_code,400)
        for i in range(8):
            response=self.post('/demo/access/',{'access_code':'wrong'})
            self.assertEqual(response.status_code,401,i)
        response=self.post('/demo/access/',{'access_code':'visitor-example'})
        self.assertEqual(response.status_code,429)
        self.assertEqual(response.headers['Retry-After'],'600')
        with self.client.session_transaction() as sess:
            token=sess['_csrf']
        response=self.client.post('/demo/access/',data={'access_code':'visitor-example','csrfmiddlewaretoken':token},headers={'X-Forwarded-For':'1.2.3.4'})
        self.assertEqual(response.status_code,429)

    def test_unauthorized_background_request_does_not_erase_gate_form_token(self):
        self.client.get('/demo/access/')
        with self.client.session_transaction() as sess:
            token=sess['_csrf']
        self.client.get('/favicon.ico')
        response=self.client.post('/demo/access/',data={'csrfmiddlewaretoken':token,'access_code':'visitor-example'})
        self.assertEqual(response.status_code,303)
        self.assertEqual(response.location,'/accounts/login/')

    def test_demo_passwords_are_random_and_gate_headers_are_private(self):
        from werkzeug.security import check_password_hash
        with app.app_context():
            self.assertFalse(check_password_hash(db().execute('SELECT password FROM users WHERE id=1').fetchone()[0],'Yanlu2026!'))
        response=self.client.get('/demo/access/')
        self.assertEqual(response.headers['Cache-Control'],'no-store')
        self.assertEqual(response.headers['X-Frame-Options'],'DENY')
        self.assertIn('noindex',response.headers['X-Robots-Tag'])
        self.assertIn("frame-ancestors 'none'",response.headers['Content-Security-Policy'])

    def test_secure_cookie_on_https(self):
        app.config['SESSION_COOKIE_SECURE']=True
        response=self.client.get('/demo/access/',base_url='https://demo.example')
        self.assertIn('Secure;',response.headers['Set-Cookie'])
        self.assertIn('HttpOnly;',response.headers['Set-Cookie'])
        self.assertIn('Strict-Transport-Security',response.headers)

    def test_online_backup_is_consistent_and_retains_latest_seven(self):
        folder=Path(self.temp.name)/'backups'
        for _ in range(8):
            snapshot=backup(app.config['DATABASE'],folder)
        self.assertEqual(len(list(folder.glob('*.sqlite3'))),7)
        with closing(sqlite3.connect(snapshot)) as connection:
            self.assertEqual(connection.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM mentors').fetchone()[0],9)


if __name__=='__main__':
    unittest.main()
