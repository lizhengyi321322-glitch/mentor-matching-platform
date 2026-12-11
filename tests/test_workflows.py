"""Behavior tests for matching, quota consistency, permissions and batch controls."""
import io
import json
import tempfile
import unittest
from pathlib import Path

from app import app, db, init_db


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        app.config.update(TESTING=True, DATABASE=str(Path(self.temp.name) / 'test.sqlite3'), DEMO_MODE=True)
        with app.app_context():
            init_db()
        self.client = app.test_client()

    def tearDown(self):
        self.temp.cleanup()

    def post(self, path, data=None):
        self.client.get('/health')
        with self.client.session_transaction() as sess:
            sess.setdefault('_csrf', 'test-token')
            token = sess['_csrf']
        return self.client.post(path, data={'csrfmiddlewaretoken': token, **(data or {})}, follow_redirects=False)

    def login(self, uid):
        response = self.post('/accounts/demo-login/', {'user_id': str(uid)})
        self.assertEqual(response.status_code, 302)

    def query(self, sql, args=()):
        with app.app_context():
            return db().execute(sql, args).fetchall()

    def test_every_role_renders_and_permissions_are_enforced(self):
        for uid, paths in [(1, ['/manage/','/notifications/']), (2, ['/teacher/','/teacher/intents/new/','/group/']),
            (8, ['/teacher/']), (20, ['/student/invitations/','/student/profile/','/student/applications/','/mentors/1/']),
            (9, ['/group/']), (17, ['/student/applications/'])]:
            self.login(uid)
            for path in paths:
                self.assertEqual(self.client.get(path).status_code, 200, (uid,path))
        self.assertEqual(self.client.get('/manage/').status_code, 403)
        self.assertEqual(self.post('/teacher/claim/').status_code, 403)

    def test_full_match_flow_and_last_seat_cannot_be_double_booked(self):
        self.login(2)
        aid = self.query('SELECT id FROM applications WHERE student_id=17 AND mentor_id=1')[0][0]
        self.assertEqual(self.post(f'/teacher/applications/{aid}/invite/').status_code, 302)
        iid = self.query('SELECT id FROM invitations WHERE student_id=17')[0][0]
        self.login(17)
        self.assertEqual(self.post(f'/student/invitations/{iid}/accept/').status_code, 302)
        states = [x[0] for x in self.query('SELECT status FROM applications WHERE student_id=17 ORDER BY priority')]
        self.assertEqual(states, ['accepted','closed','closed'])
        self.assertEqual(self.post(f'/student/invitations/{iid}/accept/').status_code, 409)
        self.login(20)
        other = self.query('SELECT id FROM invitations WHERE student_id=20')[0][0]
        self.assertEqual(self.post(f'/student/invitations/{other}/accept/').status_code, 409)
        self.assertEqual(self.query("SELECT COUNT(*) FROM memberships WHERE mentor_id=1 AND status='active'")[0][0], 2)

    def test_signup_apply_reorder_withdraw_and_duplicate_limit(self):
        response = self.post('/accounts/register/', dict(username='202612345',real_name='测试学生',email='test@example.edu.cn',
            password1='Complex123!',password2='Complex123!',research_interests='计算机视觉,深度学习'))
        self.assertEqual(response.status_code,302)
        intro='我有扎实的编程与数学基础，希望从基础论文复现开始参与研究。'
        self.assertEqual(self.post('/mentors/1/apply/',dict(intro=intro)).status_code,302)
        self.assertEqual(self.post('/mentors/1/apply/',dict(intro=intro)).status_code,409)
        self.assertEqual(self.post('/mentors/2/apply/',dict(intro=intro)).status_code,302)
        aid=self.query('SELECT id FROM applications WHERE student_id=(SELECT id FROM users WHERE username=?) AND mentor_id=2',('202612345',))[0][0]
        self.assertEqual(self.post(f'/student/applications/{aid}/up/').status_code,302)
        self.assertEqual(self.query('SELECT priority FROM applications WHERE id=?',(aid,))[0][0],1)
        self.assertEqual(self.post(f'/student/applications/{aid}/withdraw/').status_code,302)
        self.assertEqual(self.query('SELECT status FROM applications WHERE id=?',(aid,))[0][0],'withdrawn')
        self.assertEqual(self.post('/mentors/8/apply/',dict(intro=intro)).status_code,409)

    def test_frozen_and_archived_batches_are_enforced_on_server(self):
        self.login(1)
        self.assertEqual(self.post('/manage/batch/',{'state':'archived'}).status_code,409)
        self.assertEqual(self.post('/manage/batch/',{'state':'frozen'}).status_code,302)
        self.login(20)
        iid=self.query('SELECT id FROM invitations WHERE student_id=20')[0][0]
        self.assertEqual(self.post(f'/student/invitations/{iid}/accept/').status_code,409)
        self.login(9)
        gid=self.query('SELECT id FROM memberships WHERE student_id=9')[0][0]
        self.assertEqual(self.post(f'/group/{gid}/record/',{'kind':'report','content':'冻结期仍可提交周报。'}).status_code,302)
        self.login(1)
        self.assertEqual(self.post('/manage/batch/',{'state':'archived'}).status_code,302)
        self.assertEqual(self.post('/manage/batch/',{'state':'open'}).status_code,409)
        self.login(9)
        self.assertEqual(self.post(f'/group/{gid}/record/',{'kind':'report','content':'归档后不能提交。'}).status_code,409)

    def test_group_records_are_private_and_release_returns_a_seat(self):
        gid=self.query('SELECT id FROM memberships WHERE student_id=9')[0][0]
        self.login(20)
        self.assertEqual(self.post(f'/group/{gid}/record/',{'kind':'report','content':'越权写入'}).status_code,403)
        self.login(9)
        self.assertEqual(self.post(f'/group/{gid}/record/',{'kind':'task','content':'学生不能布置导师任务'}).status_code,403)
        self.assertEqual(self.post(f'/group/{gid}/record/',{'kind':'report','title':'第一周','content':'已完成环境准备。'}).status_code,302)
        self.login(2)
        self.assertIn('第一周',self.client.get('/group/').text)
        self.assertEqual(self.post(f'/group/{gid}/release/').status_code,302)
        self.assertEqual(self.query('SELECT status FROM memberships WHERE id=?',(gid,))[0][0],'released')
        self.assertEqual(len(self.query('SELECT * FROM records WHERE membership_id=?',(gid,))),1)

    def test_claim_and_correction_require_admin_approval(self):
        self.login(8)
        self.assertEqual(self.post('/teacher/claim/').status_code,302)
        self.assertEqual(self.post('/teacher/correction/',{'field':'lab','value':'决策智能实验室','reason':'院系调整'}).status_code,302)
        cid=self.query('SELECT id FROM corrections')[0][0]
        old=json.loads(self.query('SELECT data FROM mentors WHERE id=7')[0][0])
        self.assertNotEqual(old['lab'],'决策智能实验室')
        self.login(1)
        self.assertEqual(self.post(f'/manage/corrections/{cid}/approve/').status_code,302)
        new=json.loads(self.query('SELECT data FROM mentors WHERE id=7')[0][0])
        self.assertEqual(new['lab'],'决策智能实验室')

    def test_xlsx_import_is_atomic_and_export_is_readable(self):
        from openpyxl import Workbook, load_workbook
        self.login(1)
        wb=Workbook();ws=wb.active
        ws.append(['姓名','职称','院系','实验室','研究方向','招生名额','研究简介'])
        ws.append(['新导师','教授','计算机学院','新实验室','深度学习',3,'新导师简介'])
        ws.append(['陈明远','教授','计算机学院','','',2,'重复'])
        buffer=io.BytesIO();wb.save(buffer);buffer.seek(0)
        self.assertEqual(self.post('/manage/import/',{'file':(buffer,'mentors.xlsx')}).status_code,400)
        self.assertEqual(self.query('SELECT COUNT(*) FROM mentors')[0][0],9)
        ws.delete_rows(3);buffer=io.BytesIO();wb.save(buffer);buffer.seek(0)
        self.assertEqual(self.post('/manage/import/',{'file':(buffer,'mentors.xlsx')}).status_code,302)
        response=self.client.get('/manage/export.xlsx')
        self.assertEqual(response.status_code,200)
        self.assertEqual(load_workbook(io.BytesIO(response.data)).active.max_row,11)

    def test_csrf_open_redirect_and_demo_switch(self):
        self.assertEqual(self.client.post('/accounts/demo-login/',data={'user_id':'1'}).status_code,403)
        response=self.post('/accounts/login/?next=https://example.com/',{'username':'chen','password':'Yanlu2026!'})
        self.assertEqual(response.location,'/dashboard/')
        app.config['DEMO_MODE']=False
        self.assertEqual(self.post('/accounts/demo-login/',{'user_id':'1'}).status_code,404)
        self.assertNotIn('class="demo-accounts"',self.client.get('/accounts/login/').text)

    def test_reset_link_is_local_expiring_and_single_use(self):
        response=self.post('/accounts/forgot/',{'email':'jiang@example.edu.cn'})
        import re
        reset_path=re.search(r'href="(/accounts/reset/[^"]+)"',response.text).group(1)
        self.assertEqual(self.post(reset_path,{'password':'NewPassword123!'}).status_code,302)
        self.assertEqual(self.client.get(reset_path).status_code,400)
        response=self.post('/accounts/login/',{'username':'jiang','password':'NewPassword123!'})
        self.assertEqual(response.status_code,302)

    def test_expired_invitation_can_be_sent_again(self):
        self.login(2)
        aid=self.query('SELECT id FROM applications WHERE student_id=17 AND mentor_id=1')[0][0]
        self.post(f'/teacher/applications/{aid}/invite/')
        with app.app_context():
            db().execute("UPDATE invitations SET expires='2020-01-01T00:00:00+00:00' WHERE student_id=17")
            db().commit()
        self.client.get('/teacher/')
        self.assertEqual(self.query('SELECT status FROM applications WHERE id=?',(aid,))[0][0],'pending')
        self.assertEqual(self.post(f'/teacher/applications/{aid}/invite/').status_code,302)


if __name__=='__main__':
    unittest.main()
