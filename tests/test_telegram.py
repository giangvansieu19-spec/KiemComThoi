"""All Telegram traffic is mocked. Use only disposable settings and run history."""
from io import BytesIO
import threading
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import openpyxl
import app
from core import telegram as tg


class TelegramTest(unittest.TestCase):
    def setUp(self):
        self.root=app.DATA/('test-'+app.uid())
        self.root.mkdir()
        self.addCleanup(self.root.rmdir)
        self.addCleanup(lambda: [f.unlink() for f in self.root.iterdir() if f.is_file()])
        def clean_config():
            folder=self.root/'telegram'
            if folder.exists():
                for file in folder.iterdir(): file.unlink()
                folder.rmdir()
        self.addCleanup(clean_config)
        self.enterContext(patch.object(app,'DATA',self.root))
        self.enterContext(patch.object(app,'job',dict(busy=False,steps=[])))
        self.enterContext(patch.object(app,'stop',threading.Event()))
        self.enterContext(patch.object(tg,'delivery',{}))
        self.enterContext(patch.object(tg,'_pending',set()))
        with app.closing(app.db()) as db:
            db.execute('CREATE TABLE items(id TEXT PRIMARY KEY,k TEXT,v TEXT)')
        self.post=self.enterContext(patch.object(tg.requests,'post'))
        self.post.return_value.status_code=200
        self.post.return_value.json.return_value=dict(ok=True,result={})
        self.env=app.put('env',dict(name='Staging',url='https://stage.example'))['id']
        self.token='123456789:'+'a'*35
        self.args=dict(op='saveTelegram',enabled=True,envs=[self.env],chat='-10012345',botToken=self.token)
        self.run_row=dict(name='=Demo',status='Lỗi',seconds=2,failedStep=1,steps=[['Nhập','private','never-share']],
                          error='Timeout never-share',shot='a'*32+'.png',markKind='target')
        self.report=dict(project='QA',env='Stage',flows=['Create','Accept'],total=3,seconds=4,
                         rows=[tg.entry(self.run_row)],date='today',failed=False,stopped=False)

    def test_malformed_settings_do_not_block_ui(self):
        for bad in ([],None,dict(enabled=True),dict(tg.DEFAULTS,envs=[1])):
            tg.save(self.root,tg.SHARED,bad)
            state=app.api(dict(op='state'))
            self.assertTrue(state['telegram']['invalid'])
            self.assertFalse(state['telegram']['enabled'])
        app.api(dict(op='forgetTelegram'))
        app.api(self.args)
        self.assertTrue(tg.public(self.root,'default')['enabled'])

    def test_forget_while_sending_cancels_attachments(self):
        app.api(dict(self.args,photo=True,excel=True))
        (self.root/self.run_row['shot']).write_bytes(b'annotated')
        sent=[]
        def send(token,method,*args):
            sent.append(method)
            app.api(dict(op='forgetTelegram'))
        with patch.object(tg,'call',send):
            tg.schedule(self.root,'default',self.env,self.report,app.secret)
            tg._executor.submit(lambda:None).result(timeout=5)
        self.assertEqual(sent,['sendMessage'])
        self.assertFalse(tg.pending())
        self.assertNotIn('default',tg.delivery)

    def test_private_settings(self):
        self.assertFalse(app.api(dict(op='state'))['telegram']['enabled'])
        app.api(self.args)
        saved=tg.load(self.root,'default')
        self.assertEqual(tg.token_for(saved,app.secret),self.token)
        self.assertNotIn(self.token,str(saved))
        state=app.api(dict(op='state'))
        self.assertTrue(state['telegram']['saved'])
        self.assertNotIn(saved['secret'],str(state))
        with ZipFile(BytesIO(app.backup_request('export'))) as z:
            self.assertFalse(any(saved['secret'].encode() in z.read(f) for f in z.namelist()))
        other=tg.public(self.root,'a'*32)
        self.assertTrue(other['saved'])
        self.assertFalse(tg.applies(other,'a'*32))
        app.api(dict(self.args,botToken='',enabled=False))
        self.assertEqual(tg.load(self.root,'default')['secret'],saved['secret'])
        app.api(dict(op='forgetTelegram'))
        self.assertFalse(tg.load(self.root,'default'))

    def test_shared_scope(self):
        second=app.put('projects',dict(name='Second'))['id']
        app.api(self.args)
        config=tg.load(self.root,'default')
        tg.path(self.root,tg.SHARED).unlink()
        for k in ('projectIds','allProjects'):
            config.pop(k)
        tg.save(self.root,'default',config)
        self.assertEqual(tg.public(self.root,second)['projectIds'],['default'])
        args=dict(self.args,botToken='',project=second,mode='all')
        with self.assertRaises(ValueError):
            app.api(dict(args,projectIds=[second]))
        for ids in ([],['invalid']):
            with self.assertRaises(ValueError):
                app.api(dict(args,projectIds=ids))
        app.api(dict(args,projectIds=['default',second]))
        self.assertEqual(tg.load(self.root,second)['secret'],config['secret'])
        with patch.object(tg._executor,'submit') as thread:
            def run(pid,env=self.env):
                tg.schedule(self.root,pid,env,self.report,app.secret)
            run(second)
            run('default')
            run(second,'other')
            run('b'*32)
            self.assertEqual(thread.call_count,2)
            tg.remove_project(self.root,second)
            run(second)
            tg.remove_project(self.root,'default')
            run('default')
            self.assertEqual(thread.call_count,2)
            app.api(dict(args,allProjects=True))
            third=app.put('projects',dict(name='Third'))['id']
            tg.remove_project(self.root,second)
            run(third)
            self.assertEqual(thread.call_count,3)

    def test_chat_discovery_and_errors(self):
        self.post.return_value.json.return_value=dict(ok=True,result=[
            dict(message=dict(text='/qa_id@demo',chat=dict(id=-123,title='QA'))),
            dict(message=dict(text='private',chat=dict(id=101,title='Hidden')))])
        data=app.api(dict(self.args,op='telegramChats'))
        self.assertEqual(data['chats'],[dict(id='-123',name='QA')])
        self.post.side_effect=tg.requests.ConnectionError(self.token)
        with self.assertRaises(ValueError) as err: app.api(dict(self.args,op='testTelegram'))
        self.assertNotIn(self.token,str(err.exception))
        self.assertFalse(tg.load(self.root,'default'))
        with self.assertRaises(ValueError): app.api(dict(self.args,envs=['foreign']))
        with self.assertRaises(ValueError): app.api(dict(self.args,botToken='bad'))

    def test_filtered_dispatch(self):
        with patch.object(tg._executor,'submit') as thread:
            def schedule(env):
                tg.schedule(self.root,'default',env,self.report,app.secret)
            schedule(self.env)
            app.api(self.args)
            schedule('other')
            self.report['rows'][0]['status']='PASS'
            schedule(self.env)
            thread.assert_not_called()
            self.report['rows'][0]['status']='FAIL'
            schedule(self.env)
            thread.assert_called_once()
            self.assertTrue(tg.pending())
            app.api(dict(self.args,mode='flow'))
            self.report['flows']=[]
            schedule(self.env)
            self.assertEqual(thread.call_count,1)
            app.api(dict(self.args,mode='all'))
            schedule(self.env)
            self.assertEqual(thread.call_count,2)
            tg.disable_all(self.root)
            schedule(self.env)
            self.assertEqual(thread.call_count,2)

    def test_safe_attachments_and_redaction(self):
        app.api(dict(self.args,photo=True,excel=True))
        config=tg.load(self.root,'default')
        (self.root/self.run_row['shot']).write_bytes(b'annotated')
        for protected in (True,False):
            self.post.reset_mock()
            self.report['rows'][0]['protected']=protected
            tg.deliver(self.root,'default',config,self.report,app.secret)
            calls=self.post.call_args_list
            self.assertEqual([c.args[0].split('/')[-1] for c in calls],
                             ['sendMessage','sendDocument']+([] if protected else ['sendPhoto']))
            text=calls[0].kwargs['data']['text']
            self.assertIn('NOT RUN 2',text)
            self.assertNotIn('never-share',text)
            book=openpyxl.load_workbook(BytesIO(calls[1].kwargs['files']['document'][1]))
            self.assertEqual(book.active['B2'].data_type,'s')
            self.assertNotIn('never-share',str(list(book.active.values)))
        self.post.side_effect=tg.requests.Timeout(self.token)
        tg.deliver(self.root,'default',config,self.report,app.secret)
        self.assertNotIn(self.token,tg.delivery['default'])

    def test_single_summary_for_multiple_flows(self):
        ids=[app.put('cases',dict(name=name,envId=self.env,steps=[['Thấy','Home','']]))['id']
             for name in ('One','Two')]
        suites=[app.api(dict(op='saveSuite',name=str(i),ids=[key],env=self.env))['id']
                for i,key in enumerate(ids)]
        data=dict(op='run',env=self.env,ids=ids,suiteIds=suites)
        app.prepare_run(data,'default')
        app.api(dict(self.args,mode='all'))
        self.post.reset_mock()
        with patch.object(app,'sync_playwright'),patch.object(tg._executor,'submit') as thread:
            app.worker(data)
            thread.assert_called_once()
            target,*args=thread.call_args.args
            target(*args)
        self.assertEqual(self.post.call_count,1)
        self.assertIn('PASS 2/2',self.post.call_args.kwargs['data']['text'])
        self.assertFalse(app.job['busy'])
