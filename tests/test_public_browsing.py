import tempfile
import time
import unittest
from pathlib import Path
from werkzeug.security import generate_password_hash
from app import app, db, init_db
from scripts.provision_public_logins import provision

class PublicBrowsingTests(unittest.TestCase):
    def setUp(self):
        self.original=dict(app.config)
        self.temp=tempfile.TemporaryDirectory()
        app.config.update(TESTING=True,RESTRICTED_DEMO=True,PUBLIC_BROWSING=True,DEMO_MODE=True,
            DATABASE=str(Path(self.temp.name)/'demo.sqlite3'),SESSION_COOKIE_SECURE=False,
            DEMO_OWNER_CODE_HASH=generate_password_hash('owner-only',method='pbkdf2:sha256:1000'),
            DEMO_VISITOR_CODE_HASH=generate_password_hash('old-visitor',method='pbkdf2:sha256:1000'))
        with app.app_context():init_db()
        self.accounts=provision(app.config['DATABASE'],Path(self.temp.name)/'private')
        self.client=app.test_client()

    def tearDown(self):
        app.config.clear();app.config.update(self.original);self.temp.cleanup()

    def post(self,path,data):
        self.client.get('/accounts/login/')
        with self.client.session_transaction() as sess:
            token=sess.setdefault('_csrf','test-token')
        return self.client.post(path,data={'csrfmiddlewaretoken':token,**data})

    def login(self,username):
        account=next(a for a in self.accounts if a['username']==username)
        return self.post('/accounts/login/',{'username':username,'password':account['password']})

    def test_anonymous_browsing_search_and_details_are_public(self):
        for path in ['/','/mentors/','/mentors/?q=陈明远','/mentors/1/','/mentors/8/']:
            response=self.client.get(path)
            self.assertEqual(response.status_code,200,path)
        self.assertIn('登录后',self.client.get('/mentors/1/').text)

    def test_anonymous_reading_and_posting_private_data_require_login(self):
        for path in ['/student/profile/','/student/applications/','/teacher/','/group/','/notifications/']:
            r=self.client.get(path);self.assertEqual(r.status_code,303,path);self.assertEqual(r.location,'/accounts/login/')
        r=self.client.post('/mentors/1/apply/',data={'intro':'不应写入'})
        self.assertEqual(r.status_code,303)

    def test_password_login_preserves_role_permissions_and_logout(self):
        self.assertEqual(self.login('wutong').status_code,302)
        self.assertEqual(self.client.get('/student/applications/').status_code,200)
        self.assertEqual(self.client.get('/teacher/').status_code,403)
        self.assertEqual(self.post('/accounts/logout/',{}).status_code,302)
        self.assertEqual(self.client.get('/').status_code,200)
        self.assertEqual(self.client.get('/student/profile/').status_code,303)
        self.assertEqual(self.login('chen').status_code,302)
        self.assertEqual(self.client.get('/teacher/').status_code,200)

    def test_public_login_has_no_passwordless_identity_switch(self):
        text=self.client.get('/accounts/login/').text
        self.assertIn('name="password"',text)
        self.assertNotIn('name="user_id"',text)
        for uid in ('1','2','17'):
            self.assertEqual(self.post('/accounts/demo-login/',{'user_id':uid}).status_code,403)
        self.assertEqual(self.post('/demo/access/',{'access_code':'old-visitor'}).status_code,401)

    def test_admin_requires_owner_code_even_after_student_login(self):
        self.login('wutong')
        self.assertEqual(self.client.get('/manage/').location,'/demo/access/')
        self.assertEqual(self.post('/manage/batch/',{'state':'frozen'}).status_code,403)
        self.assertEqual(self.post('/demo/access/',{'access_code':'owner-only'}).location,'/manage/')
        self.assertEqual(self.client.get('/manage/').status_code,200)
        self.post('/accounts/logout/',{})
        self.assertEqual(self.client.get('/manage/').status_code,303)
        self.assertEqual(self.client.get('/').status_code,200)

    def test_old_sessions_and_expired_owner_cannot_keep_operating(self):
        with self.client.session_transaction() as sess:sess['uid']=17
        self.assertEqual(self.client.get('/student/profile/').status_code,303)
        self.post('/demo/access/',{'access_code':'owner-only'})
        with self.client.session_transaction() as sess:sess['demo_access_expires']=time.time()-1
        self.assertEqual(self.client.get('/').status_code,200)
        self.assertEqual(self.client.get('/manage/').status_code,303)

    def test_account_guessing_is_limited(self):
        for _ in range(8):
            self.assertEqual(self.post('/accounts/login/',{'username':'wutong','password':'wrong'}).status_code,200)
        self.assertEqual(self.login('wutong').status_code,429)

    def test_provisioning_is_repeatable_and_keeps_existing_records(self):
        again=provision(app.config['DATABASE'],Path(self.temp.name)/'private')
        self.assertEqual(self.accounts,again)
        with app.app_context():
            self.assertEqual(db().execute('SELECT COUNT(*) FROM mentors').fetchone()[0],9)
            self.assertEqual(db().execute('SELECT COUNT(*) FROM applications').fetchone()[0],3)

if __name__=='__main__':unittest.main()
