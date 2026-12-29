"""Project-scoped environment regression tests using disposable SQLite files."""
from contextlib import closing
import json
import sqlite3
import unittest
from unittest.mock import patch

import app
from core import environments


class EnvironmentTests(unittest.TestCase):
    def setUp(self):
        self.folder=app.DATA/('test-'+app.uid())
        self.folder.mkdir()
        self.addCleanup(self.folder.rmdir)
        self.addCleanup(lambda:[f.unlink() for f in self.folder.iterdir() if f.is_file()])
        self.enterContext(patch.object(app,'DATA',self.folder))
        self.enterContext(patch.object(app,'job',dict(busy=False,steps=[])))
        self.enterContext(patch.object(app,'transfer',app.qa_backup.Transfer()))
        with closing(app.db()) as con:
            con.execute('CREATE TABLE items(id TEXT PRIMARY KEY,k TEXT,v TEXT)')
        self.b=app.put('projects',dict(name='B'))['id']

    def legacy(self,kind,**fields):
        key=app.uid()
        with closing(app.db()) as con,con:
            environments.write(con,kind,dict(fields,id=key))
        return key

    def test_shared_environment_and_history(self):
        old=self.legacy('env',name='Stage',url='https://example.org')
        account=self.legacy('accounts',name='QA',user='user',role='QA',rights='read',secret='private',env=old)
        source=self.legacy('sources',name='Sample',file=app.uid()+'.xlsx',envId=old)
        for pid in ('default',self.b):
            case=app.put('cases',dict(project=pid,name='Check',steps=[],envId=old))
            app.put('runs',dict(project=pid,name='Check',case=case['id'],steps=[],envId=old,
                                accountId=account,sourceId=source))
        backup=environments.upgrade(self.folder)
        with closing(sqlite3.connect(self.folder/backup)) as con:
            self.assertNotIn('project',json.loads(con.execute("SELECT v FROM items WHERE k='env'").fetchone()[0]))
        self.assertIsNone(environments.upgrade(self.folder))
        envs=set()
        for pid in ('default',self.b):
            state=app.api(dict(op='state',project=pid))
            self.assertEqual(len(state['env']),1)
            env=state['env'][0]['id']
            envs.add(env)
            self.assertEqual(state['accounts'][0]['env'],env)
            self.assertNotIn('secret',state['accounts'][0])
            self.assertEqual(state['sources'][0]['envId'],env)
            self.assertEqual(state['cases'][0]['envId'],env)
            run=state['runs'][0]
            self.assertEqual(run['envId'],env)
            self.assertEqual(run['accountId'],state['accounts'][0]['id'])
            self.assertEqual(run['sourceId'],state['sources'][0]['id'])
        self.assertEqual(len(envs),2)

    def test_pending_manual_assignment(self):
        old=self.legacy('env',name='Prod',url='https://prod.example.org')
        self.legacy('accounts',name='QA',env=old,secret='private')
        environments.upgrade(self.folder)
        state=app.api(dict(op='state'))
        self.assertFalse(state['env'] or state['accounts'])
        self.assertEqual([r['id'] for r in state['pendingEnvironments']],[old])
        request=dict(op='assignEnvironment',kind='env',id=old,project=self.b)
        app.api(request)
        with self.assertRaises(ValueError): app.api(dict(request,project='default'))
        state=app.api(dict(op='state',project=self.b))
        self.assertTrue(state['env'][0]['production'])
        self.assertEqual(state['accounts'][0]['env'],old)
        self.assertFalse(state['pendingEnvironments'])

    def test_restore_legacy_backup(self):
        old=self.legacy('env',name='Stage',url='https://example.org')
        app.put('cases',dict(project=self.b,name='Sample',envId=old,steps=[['Thấy','Home','']]))
        raw=app.backup_request('export')
        preview=app.backup_request('preview',raw)
        app.backup_request('restore',raw,preview['token'])
        self.assertEqual(app.get('env',old)['project'],self.b)
        self.assertFalse(app.api(dict(op='state'))['env'])

    def test_cross_project_requests(self):
        env=app.api(dict(op='save',kind='env',name='Demo',url='https://a.example.org'))['id']
        other=app.api(dict(op='save',kind='env',name='Demo',url='https://b.example.org',project=self.b))['id']
        account=app.put('accounts',dict(name='A',env=env))['id']
        src=app.put('sources',dict(name='A',envId=env))['id']
        state=app.api(dict(op='state',project=self.b))
        self.assertEqual([e['id'] for e in state['env']],[other])
        self.assertFalse(state['sources'] or state['accounts'])
        for request in (dict(op='record'),dict(op='check'),dict(op='pick'),dict(op='run',ids=['a']),
                        dict(op='save',kind='cases',name='B'),dict(op='saveVariable',name='v',value='1'),
                        dict(op='save',kind='accounts',name='B'),dict(op='assignSource',id=src),
                        dict(op='delete',kind='env',id=env),dict(op='delete',kind='accounts',id=account),
                        dict(op='delete',kind='sources',id=src),dict(op='upload',kind='sources')):
            with self.subTest(request=request),self.assertRaises(ValueError):
                app.api(dict(request,project=self.b,env=env))
        self.assertFalse(app.job['busy'])

    def test_ambiguous_account_is_not_automatically_shared(self):
        env=self.legacy('env',name='Stage',url='https://example.org')
        account=self.legacy('accounts',name='Tester',env=env,secret='private')
        for pid in ('default',self.b):
            app.put('cases',dict(project=pid,name='Check',steps=[],envId=env))
        environments.upgrade(self.folder)
        state=app.api(dict(op='state',project=self.b))
        self.assertFalse(state['accounts'])
        self.assertNotIn('private',str(state))
        self.assertEqual(state['pendingEnvironments'][0]['id'],account)
        app.api(dict(op='assignEnvironment',kind='accounts',id=account,project=self.b,env=state['env'][0]['id']))
        self.assertEqual(app.get('accounts',account)['project'],self.b)
        self.assertFalse(app.api(dict(op='state'))['accounts'])

    def test_failed_migration_rolls_back(self):
        env=self.legacy('env',name='Stage',url='https://example.org')
        with patch.object(environments,'write',side_effect=sqlite3.OperationalError('disk full')):
            with self.assertRaises(sqlite3.OperationalError): environments.upgrade(self.folder)
        self.assertNotIn('project',app.get('env',env))
        self.assertEqual(len(list(self.folder.glob('QA_before_env_*.db'))),1)
