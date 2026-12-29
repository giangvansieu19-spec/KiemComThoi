import base64
import io
import json
import sqlite3
import unittest
import threading
import http.client
import zipfile
from unittest.mock import patch
import app


class BackupTests(unittest.TestCase):
    def setUp(self):
        folder=app.DATA/('test-'+app.uid())
        folder.mkdir()
        self.addCleanup(folder.rmdir)
        self.addCleanup(lambda: [f.unlink() for f in folder.iterdir() if f.is_file()])
        self.enterContext(patch.object(app,'DATA',folder))
        self.enterContext(patch.object(app,'job',{'busy':False,'steps':[]}))
        self.enterContext(patch.object(app,'transfer',app.qa_backup.Transfer()))
        con=app.db()
        con.execute('CREATE TABLE items(id TEXT PRIMARY KEY,k TEXT,v TEXT)')
        con.close()
        env=app.put('env',dict(name='Test',url='https://example.org'))
        app.put('accounts',dict(name='Test',user='user',role='QA',rights='read',
                                env=env['id'],secret='PRIVATE_CREDENTIAL'))
        self.file=folder/(app.uid()+'.pdf')
        self.file.write_bytes(b'document')
        app.put('docs',dict(name='sample.pdf',file=self.file.name))
        self.raw=app.backup_request('export')
        self.info=app.backup_request('preview',self.raw)
        self.extra=app.put('projects',dict(name='Another project'))

    def restore(self):
        return app.backup_request('restore',self.raw,self.info['token'])

    def test_telegram_error_rolls_back_restore(self):
        with patch.object(app.qa_telegram,'disable_all',side_effect=PermissionError):
            with self.assertRaisesRegex(ValueError,'Telegram'): self.restore()
        self.assertEqual(app.get('projects',self.extra['id']),self.extra)
        self.assertEqual(self.file.read_bytes(),b'document')

    def test_telegram_error_rolls_back_delete(self):
        pid=self.extra['id']
        preview=app.change_project(dict(op='projectPreview'),pid)
        request=dict(op='deleteProject',confirm=self.extra['name'],revision=preview['revision'])
        with patch.object(app.qa_telegram,'remove_project',side_effect=PermissionError):
            with self.assertRaisesRegex(ValueError,'Telegram'): app.change_project(request,pid)
        self.assertEqual(app.get('projects',pid),self.extra)
        self.assertFalse(app.rows('audit'))

    def test_project_backup_keeps_attachments(self):
        target=app.DATA/'project.zip'
        app.qa_projects.archive(app.DATA,target,self.extra,{},[self.file.name])
        with zipfile.ZipFile(target) as archive:
            self.assertEqual(archive.read('documents/'+self.file.name),b'document')

    def test_legacy_suite_order_after_restore(self):
        env=app.rows('env')[0]['id']
        key=app.put('cases',dict(name='Demo',envId=env,steps=[['Thấy','OK','']]))['id']
        older=app.put('suites',dict(name='Legacy',ids=[key],envId=env,stopOnError=True))
        latest=app.put('suites',dict(name='Recent',ids=[key],envId=env,stopOnError=True))
        app.api(dict(op='saveSuite',id=older['id'],env=env,name='Renamed',ids=[key],priority='Cao'))
        self.assertEqual([s['name'] for s in app.ordered_suites('default',env)],['Recent','Renamed'])
        app.api(dict(op='orderSuites',ids=[older['id'],latest['id']],env=env))
        self.raw=app.backup_request('export')
        self.info=app.backup_request('preview',self.raw)
        self.restore()
        suites=app.ordered_suites('default',env)
        self.assertEqual([s['name'] for s in suites],['Renamed','Recent'])
        self.assertEqual(suites[0]['priority'],'Cao')
        self.assertEqual(suites[0]['legacyName'],'Legacy')

    def test_fixed_files_lifecycle(self):
        env=app.rows('env')[0]['id']
        request=dict(op='save',kind='cases',name='Upload',env=env,
                     steps=[['Tải tệp lên','css=#doc','test.txt']],
                     fixedFiles={'0':dict(content='YWJj')})
        key=app.api(request)['id']
        case=app.get('cases',key)
        ref=case['fixedFiles']['0']
        self.assertEqual((app.DATA/ref).read_bytes(),b'abc')
        self.assertNotIn('YWJj',str(app.api(dict(op='state'))))
        app.check_run(dict(env=env,ids=[key]),'default')
        request['fixedFiles']={'0':dict(ref=ref)}
        with self.assertRaises(ValueError): app.api(request)
        other=app.put('env',dict(name='Other',url='https://other.example'))
        with self.assertRaises(ValueError): app.api(dict(request,id=key,env=other['id']))
        request.update(id=key,steps=[['Thấy','Ready',''],*case['steps']],fixedFiles={'1':dict(ref=ref)})
        app.api(request)
        self.assertEqual(app.get('cases',key)['fixedFiles'],{'1':ref})
        revision=app.get('cases',key)['fileRevision']
        app.api(request)
        self.assertEqual(app.get('cases',key)['fileRevision'],revision)
        self.raw=app.backup_request('export')
        self.info=app.backup_request('preview',self.raw)
        app.api(dict(request,fixedFiles={'1':dict(content='ZGVm')}))
        self.assertNotEqual(app.get('cases',key)['fileRevision'],revision)
        self.assertFalse((app.DATA/ref).exists())
        replaced=app.get('cases',key)['fixedFiles']['1']
        self.assertEqual((app.DATA/replaced).read_bytes(),b'def')
        self.restore()
        restored=app.get('cases',key)['fixedFiles']['1']
        self.assertNotEqual(restored,ref)
        self.assertEqual((app.DATA/restored).read_bytes(),b'abc')
        app.api(dict(op='delete',kind='cases',id=key))
        self.assertFalse((app.DATA/restored).exists())

    def test_fixed_files_and_prompt(self):
        env=app.rows('env')[0]['id']
        request=dict(op='save',kind='cases',name='Mixed',env=env,
                     steps=[['Tải tệp lên','css=#a','test.txt'],['Tải tệp lên','css=#b','test.txt']],
                     fixedFiles={'0':dict(content='YWJj')})
        key=app.api(request)['id']
        data=dict(env=env,ids=[key])
        with self.assertRaisesRegex(ValueError,'Chưa chọn tệp'): app.check_run(data,'default')
        data['files']={'test.txt':{}}
        app.check_run(data,'default')
        ref=app.get('cases',key)['fixedFiles']['0']
        (app.DATA/ref).unlink()
        with self.assertRaisesRegex(ValueError,'Thiếu tệp cố định'): app.check_run(data,'default')
        app.api(dict(request,id=key,fixedFiles={}))
        self.assertNotIn('fixedFiles',app.get('cases',key))

    def test_document_link_scope_and_restore(self):
        pid=self.extra['id']
        request=dict(op='save',project=pid,kind='docs',name='Hướng dẫn',
                     url='https://docs.google.com/document/d/test/edit?tab=one#heading',note='Dùng chung')
        doc=app.api(request)
        self.assertEqual(app.api(dict(op='state',project=pid))['docs'],[doc])
        self.assertEqual([x['name'] for x in app.api(dict(op='state'))['docs']],['sample.pdf'])
        for op in ('save','delete'):
            with self.assertRaises(ValueError):
                app.api(dict(request,project='default',id=doc['id'],op=op))
        updated=app.api(dict(request,id=doc['id'],name='Hướng dẫn mới',url=request['url']+'2'))
        raw=app.backup_request('export')
        app.api(dict(op='delete',kind='docs',project=pid,id=doc['id']))
        self.assertFalse(app.api(dict(op='state',project=pid))['docs'])
        info=app.backup_request('preview',raw)
        self.assertEqual(info['counts']['docs'],2)
        app.backup_request('restore',raw,info['token'])
        self.assertEqual(app.get('docs',doc['id']),updated)

    def test_document_validation(self):
        for url in ('','http://example.org','javascript:alert(1)','https://','https://a:b@example.org',
                    'https://invalid host','https://example.org:99999'):
            with self.subTest(url=url),self.assertRaises(ValueError):
                app.api(dict(op='save',kind='docs',name='Invalid',url=url))
        with self.assertRaises(ValueError):
            app.api(dict(op='upload',kind='docs',name='sample.txt',content='YQ=='))

    def test_document_project_archive(self):
        pid=self.extra['id']
        doc=app.api(dict(op='upload',kind='docs',project=pid,name='Quy trình',filename='sample.DOCX',
                         content=base64.b64encode(b'docx').decode()))
        updated=app.api(dict(op='save',kind='docs',project=pid,id=doc['id'],name='Mới',note='V2'))
        self.assertEqual(updated['file'],doc['file'])
        app.api(dict(op='save',kind='docs',project=pid,name='Link',url='https://example.org/doc'))
        preview=app.api(dict(op='projectPreview',project=pid))
        self.assertEqual(preview['counts']['docs'],2)
        res=app.api(dict(op='deleteProject',project=pid,confirm=self.extra['name'],revision=preview['revision']))
        with zipfile.ZipFile(app.DATA/res['backup']) as z:
            self.assertEqual(z.read('documents/'+doc['file']),b'docx')
            self.assertEqual(len(json.loads(z.read('project.json'))['docs']),2)
        self.assertFalse((app.DATA/doc['file']).exists())
        self.assertTrue(self.file.exists())

    def test_annotated_evidence(self):
        marked,original=(app.uid()+'.png' for _ in range(2))
        (app.DATA/marked).write_bytes(b'marked')
        (app.DATA/original).write_bytes(b'original')
        run=app.put('runs',dict(name='Test',date='2026-12-24',steps=[['Thấy','Save','']],
                                error='Timeout',status='Lỗi',seconds=1,shot=marked,originalShot=original))
        bug=app.put('bugs',dict(name='Bug',run=run['id']))
        raw=app.backup_request('export')
        info=app.backup_request('preview',raw)
        app.backup_request('restore',raw,info['token'])
        restored=app.get('runs',run['id'])
        self.assertEqual((app.DATA/restored['shot']).read_bytes(),b'marked')
        self.assertEqual((app.DATA/restored['originalShot']).read_bytes(),b'original')
        req=dict(op='clearRuns',ids=[run['id']],shots=True)
        with self.assertRaises(ValueError): app.api(req)
        app.api(dict(op='delete',kind='bugs',id=bug['id']))
        app.api(req)
        for path in app.shot_files([restored]):
            self.assertFalse((app.DATA/path).exists())

    def test_suite_backup(self):
        env=app.rows('env')[0]['id']
        case=app.put('cases',dict(name='Login',steps=[['Thấy','Home','']],envId=env))
        suite=app.api(dict(op='saveSuite',env=env,ids=[case['id']],name='Login'))
        raw=app.backup_request('export')
        app.api(dict(op='deleteSuite',env=env,id=suite['id']))
        info=app.backup_request('preview',raw)
        app.backup_request('restore',raw,info['token'])
        self.assertEqual(app.rows('suites'),[suite])

    def test_roundtrip(self):
        with zipfile.ZipFile(io.BytesIO(self.raw)) as z:
            self.assertNotIn(b'PRIVATE_CREDENTIAL',z.read('qa-studio.json'))
        self.assertEqual(self.info['counts']['accounts'],1)
        result=self.restore()
        self.assertFalse(app.rows('projects'))
        self.assertTrue(app.api(dict(op='state'))['accounts'][0]['needsPassword'])
        self.assertFalse(app.rows('accounts')[0]['secret'])
        self.assertEqual((app.DATA/app.rows('docs')[0]['file']).read_bytes(),b'document')
        prior=(app.DATA/result['backup']).read_bytes()
        preview=app.backup_request('preview',prior)
        app.backup_request('restore',prior,preview['token'])
        self.assertEqual(app.rows('projects'),[self.extra])

    def test_reject_changes_and_busy(self):
        with self.assertRaises(ValueError):
            app.backup_request('restore',self.raw+b'x',self.info['token'])
        app.job['busy']=True
        with self.assertRaises(ValueError): self.restore()
        self.assertEqual(app.rows('projects'),[self.extra])

    def test_bad_archive(self):
        for bad in ('../file','files/'+self.file.name):
            out=io.BytesIO()
            with zipfile.ZipFile(io.BytesIO(self.raw)) as src,zipfile.ZipFile(out,'w') as dest:
                dest.writestr('qa-studio.json',src.read('qa-studio.json'))
                dest.writestr(bad,b'changed')
            with self.assertRaises(ValueError):
                app.backup_request('preview',out.getvalue())
        self.assertEqual(self.file.read_bytes(),b'document')

    def test_transaction_failure(self):
        con=app.db()
        con.execute("CREATE TRIGGER stop_restore BEFORE INSERT ON items BEGIN SELECT RAISE(ABORT,'test'); END")
        con.close()
        with self.assertRaises(sqlite3.IntegrityError): self.restore()
        self.assertEqual(app.rows('projects'),[self.extra])
        self.assertEqual(app.rows('accounts')[0]['secret'],'PRIVATE_CREDENTIAL')
        self.assertEqual(list(app.DATA.glob('*.pdf')),[self.file])

    def test_missing(self):
        self.file.unlink()
        raw=app.backup_request('export')
        self.assertEqual(app.backup_request('preview',raw)['missing'],1)

    def test_http(self):
        server=app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.shutdown)
        host='127.0.0.1:'+str(server.server_port)
        with patch.object(app,'HOST',host),patch.object(app,'URL','http://'+host):
            doc=app.rows('docs')[0]
            for project,status in [('default',200),(self.extra['id'],404)]:
                conn=http.client.HTTPConnection(host,timeout=5)
                try:
                    conn.request('GET','/document?project='+project+'&id='+doc['id'])
                    response=conn.getresponse()
                    self.assertEqual(response.status,status)
                    if status==200: self.assertEqual(response.read(),b'document')
                finally: conn.close()
            for route,name in [('/','index.html'),('/demo','demo.html')]:
                conn=http.client.HTTPConnection(host,timeout=5)
                try:
                    conn.request('GET',route)
                    response=conn.getresponse()
                    self.assertEqual(response.status,200)
                    self.assertEqual(response.read(),(app.WEB/name).read_bytes())
                finally: conn.close()
            def post(action,body=b'',token=''):
                conn=http.client.HTTPConnection(host,timeout=5)
                try:
                    conn.request('POST','/backup/'+action,body,{'Origin':app.URL,'X-Preview':token})
                    response=conn.getresponse()
                    self.assertEqual(response.status,200)
                    return response.read()
                finally: conn.close()
            raw=post('export')
            self.assertTrue(zipfile.is_zipfile(io.BytesIO(raw)))
            info=json.loads(post('preview',raw))
            result=json.loads(post('restore',raw,info['token']))
            self.assertTrue((app.DATA/result['backup']).is_file())


if __name__=='__main__':
    unittest.main()
