import sqlite3
import unittest
from unittest.mock import Mock, patch
import app


class HistoryTest(unittest.TestCase):
    def setUp(self):
        url='file:'+app.uid()+'?mode=memory&cache=shared'
        db=lambda:sqlite3.connect(url,uri=True)
        keeper=db()
        keeper.execute('CREATE TABLE items(id TEXT PRIMARY KEY,k TEXT,v TEXT)')
        self.addCleanup(keeper.close)
        self.enterContext(patch.object(app,'db',db))
        self.enterContext(patch.object(app,'job',dict(busy=False,steps=[])))
        self.browser=Mock()
        self.page=self.browser.new_context.return_value.new_page.return_value
        self.env=dict(id='demo',url='http://localhost/demo',name='Demo')
        app.put('env',self.env)

    def execute(self):
        case=dict(id='sample',name='Demo',steps=[
            ['Thấy','Title',''],['Bằng','Total','42'],['Bấm','OK','']])
        app.run_case(self.browser,case,(self.env,{},{}))
        summary=app.api(dict(op='state'))['runs'][0]
        for key in ('metrics','steps','error'):
            self.assertNotIn(key,summary)
        self.assertNotIn('runs',app.api(dict(op='progress')))
        return app.api(dict(op='runDetail',id=summary['id']))['run']

    def test_watch(self):
        self.assertEqual(app.playback_options({}),(0,0))
        self.assertEqual(app.playback_options(dict(hidden=True,watch=True)),(0,0))
        self.assertEqual(app.playback_options(dict(watch=True)),(2,15))
        case=dict(id='demo',name='Demo',steps=[['Thấy','Home',''],['Bấm','OK','']])
        with patch.object(app,'stop') as stop:
            stop.is_set.return_value=False
            app.run_case(self.browser,case,(self.env,{},{}),(2,15))
            self.assertEqual(self.page.wait_for_timeout.call_count,2)
            self.page.wait_for_timeout.assert_called_with(2000)
            stop.wait.assert_called_once_with(15)
            stop.reset_mock()
            self.page.get_by_text.return_value.wait_for.side_effect=RuntimeError('Timeout')
            app.run_case(self.browser,case,(self.env,{},{}),(1,30))
            self.assertEqual(app.rows('runs')[0]['status'],'Lỗi')
            stop.wait.assert_called_once_with(30)

    def test_waits(self):
        steps=[['Chờ tải trang','',''],['Chờ chuyển trang','**/home**','','90'],
               ['Chờ hiển thị','Ready','','12'],['Chờ biến mất','Loading',''],
               ['Chờ có thể bấm','Save',''],['Chờ cố định','','2'],['Thấy','Home','']]
        case=dict(name='Wait',id='wait',steps=app.validate(steps))
        app.run_case(self.browser,case,(self.env,{},{}))
        metrics=app.rows('runs')[0]['metrics']
        self.assertEqual([m['timeout'] for m in metrics],[60,90,12,30,30,2,30])
        self.assertTrue(all(m['status']=='Đạt' for m in metrics))
        self.page.wait_for_load_state.assert_called_once_with('load')
        self.page.wait_for_url.assert_called_once_with('**/home**',wait_until='commit')
        self.page.wait_for_timeout.assert_called_once_with(2000)
        self.page.get_by_text.return_value.click.assert_called_once_with(trial=True)
        self.page.get_by_text.return_value.wait_for.assert_any_call(state='hidden')
        app.api(dict(op='timeouts',element='25',load='80',url='75'))
        self.assertEqual(app.timeout_for(steps[-1],app.wait_settings()),25)
        self.assertEqual(app.timeout_for(steps[1],app.wait_settings()),90)
        for invalid in ['0','301','2.5','text']:
            with self.assertRaises(ValueError): app.validate([['Chờ cố định','',invalid]])
            with self.assertRaises(ValueError): app.validate([['Bấm','Save','',invalid]])
        data=app.excel('cases',[case])
        app.api(dict(op='upload',kind='cases',env='demo',name='wait.xlsx',content=app.base64.b64encode(data)))
        self.assertEqual(app.rows('cases')[0]['envId'],'demo')
        self.assertEqual(app.rows('cases')[0]['steps'],steps)

    def test_sso(self):
        loc=Mock()
        field=loc.element_handle.return_value
        field.evaluate.return_value='https://login.example.org'
        req=dict(op='save',kind='env',url='https://app.example.org',name='Demo',sso='https://login.example.org/')
        with self.assertRaises(ValueError): app.api(req)
        with self.assertRaises(ValueError): app.fill_account(loc,req,'demo')
        req['confirmSSO']='https://login.example.org'
        env=app.get('env',app.api(req)['id'])
        for url in ['http://login.example.org','https://login.example.org:444','https://login.example.org.other.test']:
            field.evaluate.return_value=url
            with self.assertRaises(ValueError): app.fill_account(loc,env,'demo')
        field.fill.assert_not_called()
        for url in ['https://login.example.org:443','https://app.example.org']:
            field.evaluate.return_value=url
            app.fill_account(loc,env,'demo')
        self.assertEqual(field.fill.call_count,2)
        for url in ['https://*.example.org','https://example.org/login?token=test','http://example.org']:
            with self.assertRaises(ValueError): app.trusted_sso(url)

    def test_missing_login_account(self):
        case=app.put('cases',dict(envId='demo',name='Login',steps=[['Nhập','css=#username','{{user}}','30']]))
        with self.assertRaisesRegex(ValueError,'cần tài khoản'):
            app.api(dict(op='run',ids=[case['id']],env='demo',account=''))
        self.assertFalse(app.job['busy'])

    def test_changed_case(self):
        case=app.put('cases',dict(name='Sample',steps=[['Thấy','Hello','']]))
        app.put('runs',dict(case=case['id'],steps=case['steps']))
        self.assertFalse(app.run_summaries()[0]['changed'])
        case['steps'][0][1]='Welcome'
        app.put('cases',case)
        self.assertTrue(app.run_summaries()[0]['changed'])
        self.assertEqual(app.rows('runs')[0]['steps'][0][1],'Hello')

    def test_partial(self):
        self.page.get_by_text.return_value.evaluate.return_value='41'
        run=self.execute()
        metrics=run['metrics']
        self.assertEqual(run['failedStep'],2)
        self.assertEqual([x['status'] for x in metrics],['Đạt','Lỗi','Chưa chạy'])
        self.assertEqual(metrics[1]['actual'],'41')
        self.assertEqual(metrics[1]['expected'],'42')
        self.assertIsNone(metrics[2]['ms'])
        self.assertIsInstance(metrics[1]['ms'],int)

    def test_success(self):
        self.page.get_by_text.return_value.evaluate.return_value='42'
        run=self.execute()
        self.assertTrue(all(x['status']=='Đạt' for x in run['metrics']))
        self.assertEqual(run['envId'],'demo')

    def test_initial_failure(self):
        self.page.goto.side_effect=RuntimeError('Timeout')
        run=self.execute()
        self.assertEqual(run['failedStep'],0)
        self.assertTrue(all(x['status']=='Chưa chạy' for x in run['metrics']))

    def test_archive_restore(self):
        with self.assertRaises(ValueError): app.api(dict(op='archiveProject'))
        pid=app.api(dict(op='project',name='B'))['id']
        app.put('runs',dict(date='2010-01-01 00:00:00',shot=''))
        app.api(dict(op='archiveProject'))
        state=app.api(dict(op='state'))
        self.assertEqual(state['project'],pid)
        self.assertEqual(state['archived'][0]['id'],'default')
        app.api(dict(op='policy',project=pid,auto=True,days=7,photos=7))
        app.clear_runs({},True)
        self.assertEqual(len(app.rows('runs')),1)
        app.api(dict(op='restoreProject',project=pid,target='default'))
        self.assertEqual(app.api(dict(op='state'))['archived'],[])

    def test_delete_project(self):
        folder=app.DATA/('test-'+app.uid())
        folder.mkdir()
        self.addCleanup(folder.rmdir)
        self.enterContext(patch.object(app,'DATA',folder))
        app.api(dict(op='project',name='A',rename=True))
        pid=app.api(dict(op='project',name='B'))['id']
        app.put('cases',dict(name='B case',project=pid))
        app.put('cases',dict(name='A case'))
        shot=folder/(app.uid()+'.png')
        shot.write_bytes(b'image')
        self.addCleanup(shot.unlink,missing_ok=True)
        app.put('runs',dict(shot=shot.name))
        req=dict(op='deleteProject',confirm='wrong',revision=app.api(dict(op='projectPreview'))['revision'])
        with self.assertRaises(ValueError): app.api(req)
        req['confirm']='A'
        app.put('bugs',dict(name='changed'))
        with self.assertRaises(ValueError): app.api(req)
        req['revision']=app.api(dict(op='projectPreview'))['revision']
        app.job['busy']=True
        with self.assertRaises(ValueError): app.api(req)
        app.job['busy']=False
        with patch.object(app.zipfile,'ZipFile',side_effect=OSError('disk full')):
            with self.assertRaises(OSError): app.api(req)
        self.assertTrue(shot.exists())
        res=app.api(req)
        path=folder/res['backup']
        self.addCleanup(path.unlink)
        with app.zipfile.ZipFile(path) as z:
            self.assertEqual(z.read('images/'+shot.name),b'image')
            self.assertEqual(len(app.json.loads(z.read('project.json'))['cases']),1)
        self.assertFalse(shot.exists())
        self.assertEqual(app.rows('audit')[0]['action'],'deleteProject')
        self.assertEqual(app.rows('cases')[0]['name'],'B case')
        self.assertEqual(app.api(dict(op='state'))['project'],pid)
        self.assertEqual(len(app.projects()),1)
        with self.assertRaises(ValueError): app.api(dict(op='deleteProject',project=pid))

    def test_project_scope(self):
        app.put('cases',dict(id='sample',name='Demo',steps=[['Thấy','Title','']]))
        app.api(dict(op='project',rename=True,name='A'))
        pid=app.api(dict(op='project',name='B'))['id']
        run=self.execute()
        app.put('bugs',dict(name='Bug',run=run['id']))
        state=lambda:app.api(dict(op='state',project=pid))
        for kind in ('cases','runs','bugs'):
            self.assertEqual(state()[kind],[])
        for req in [dict(op='runDetail',id=run['id']),dict(op='delete',kind='cases',id='sample'),
                    dict(op='run',ids=['sample']),dict(op='clearRuns',ids=[run['id']])]:
            with self.assertRaises(ValueError):
                app.api(dict(**req,project=pid))
        app.api(dict(op='moveCase',id='sample',destination=pid))
        for kind in ('cases','runs','bugs'):
            self.assertEqual(len(state()[kind]),1)
            self.assertEqual(app.api(dict(op='state'))[kind],[])
        app.api(dict(op='save',kind='cases',env='demo',project=pid,name='New',steps=[['Thấy','Home','']]))
        self.assertEqual(len(state()['cases']),2)

    def test_environments(self):
        prod=app.put('env',dict(name='Site prod',url='https://prod.example.org'))
        old=app.put('cases',dict(name='Legacy',steps=[['Thấy','Home','']]))
        stage=app.api(dict(op='save',kind='cases',name='Stage',env='demo',steps=old['steps']))
        live=app.api(dict(op='save',kind='cases',name='Live',env=prod['id'],steps=old['steps']))
        src=app.put('sources',dict(name='Data'))
        user=app.put('accounts',dict(name='QA',env='demo'))
        req=dict(op='run',ids=[live['id']],env=prod['id'])
        with self.assertRaisesRegex(ValueError,'Production'): app.api(req)
        req['confirmedProd']=[prod['id'],prod['url']]
        app.check_run(req,'default')
        for extra in [dict(ids=[stage['id']]),dict(ids=[old['id']]),dict(account=user['id']),dict(source=src['id'])]:
            with self.assertRaises(ValueError): app.api(dict(req,**extra))
        app.api(dict(op='assignSource',id=src['id'],env='demo'))
        with self.assertRaises(ValueError): app.api(dict(req,source=src['id']))
        self.assertEqual([x['name'] for x in app.export_rows('cases','default',prod['id'])],['Live'])
        self.assertEqual(app.export_rows('cases','default','unassigned'),[old])
        with self.assertRaises(ValueError): app.api(dict(op='delete',kind='env',id=prod['id']))


if __name__=='__main__':
    unittest.main()
