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
