import base64
import io
import json
import unittest
import zipfile
from contextlib import closing
from unittest.mock import Mock, patch

import openpyxl
import app
import qa_variables


class VariableTests(unittest.TestCase):
    def setUp(self):
        folder=app.DATA/('test-'+app.uid())
        folder.mkdir()
        self.addCleanup(folder.rmdir)
        self.addCleanup(lambda: [f.unlink() for f in folder.iterdir() if f.is_file()])
        self.enterContext(patch.object(app,'DATA',folder))
        self.enterContext(patch.object(app,'job',dict(busy=False,steps=[])))
        self.enterContext(patch.object(app,'transfer',app.qa_backup.Transfer()))
        with closing(app.db()) as db:
            db.execute('CREATE TABLE items(id TEXT PRIMARY KEY,k TEXT,v TEXT)')
        self.env=app.put('env',dict(name='Stage',url='https://stage.example'))
        self.other=app.put('env',dict(name='Other',url='https://other.example'))
        self.project=app.put('projects',dict(name='Project B'))['id']
        self.browser=Mock()
        self.page=self.browser.new_context.return_value.new_page.return_value
        self.page.url=self.env['url']
        self.loc=self.page.locator.return_value.filter.return_value
        self.capture=self.enterContext(patch.object(app,'capture',return_value={}))

    def save(self,**change):
        d=dict(op='saveVariable',name='ma_pa',value='PA001',env=self.env['id'])
        return app.api(dict(d,**change))

    def case(self,*steps):
        return app.put('cases',dict(envId=self.env['id'],name='Tìm kiếm',steps=list(steps)))

    def run_cases(self,*cases):
        data=dict(env=self.env['id'],ids=[c['id'] for c in cases])
        if len(cases)>1: data['flow']=dict(name='Test',stopOnError=True)
        app.prepare_run(data,'default')
        app.run_batch(self.browser,data,(self.env,{},{}))
        return app.rows('runs')[0]

    def test_scope_usage_and_live_edit(self):
        self.save()
        record=app.rows('variables')[0]
        self.save(env=self.other['id'],value='PA002')
        self.save(project=self.project,value='PA003')
        with self.assertRaises(ValueError): self.save(id=record['id'],project=self.project)
        with self.assertRaises(ValueError): self.save(id=record['id'],env=self.other['id'])
        case=self.case(['Nhập','css=#q','{{ma_pa}}'],['Nhập','css=#q','Mã {{ma_pa}}'])
        self.assertEqual(self.run_cases(case)['status'],'Đạt')
        self.loc.fill.assert_called_with('Mã PA001')
        self.assertFalse(app.run_summaries()[0]['changed'])
        self.save(id=record['id'],value='PA004')
        self.assertTrue(app.run_summaries()[0]['changed'])
        self.run_cases(case)
        self.assertFalse(app.run_summaries()[0]['changed'])
        self.loc.fill.assert_called_with('Mã PA004')
        self.assertEqual(app.get('cases',case['id'])['steps'][0][2],'{{ma_pa}}')
        state=app.api(dict(op='state'))['variables']
        self.assertEqual(len(state),2)
        self.assertEqual(next(v for v in state if v['id']==record['id'])['usedBy'],['Tìm kiếm'])
        with self.assertRaises(ValueError): self.save(id=record['id'],name='changed')
        delete=dict(op='deleteVariable',env=self.env['id'],id=record['id'])
        with self.assertRaises(ValueError): app.api(delete)
        app.api(dict(delete,confirmed=True))
        with self.assertRaisesRegex(ValueError,'cần biến ma_pa'): self.run_cases(case)

    def test_validation(self):
        for key in ('user','PASS','{{id}}','ma pa','2so',''):
            with self.assertRaises(ValueError): self.save(name=key)
        self.save()
        with self.assertRaises(ValueError): self.save()
        with self.assertRaisesRegex(ValueError,'cú pháp'): self.run_cases(self.case(['Nhập','css=#q','{{ma_pa}']))
        with self.assertRaisesRegex(ValueError,'trùng tên'):
            self.run_cases(self.case(['Lưu biến','css=#id','ma_pa']))
        self.case(['Lưu biến','css=#id','dynamic'])
        with self.assertRaisesRegex(ValueError,'trùng tên'): self.save(name='dynamic')

    def test_protected_value_flow_and_backup(self):
        self.enterContext(patch.object(app,'secret',side_effect=lambda s,read=False:
                         base64.b64decode(s).decode() if read else base64.b64encode(s.encode()).decode()))
        private='sample-private-value'
        self.save(sensitive=True,value=private)
        record=app.rows('variables')[0]
        self.assertNotIn(private,json.dumps(record))
        self.save(id=record['id'],sensitive=True,value='',note='Updated')
        field=self.loc.element_handle.return_value
        field.evaluate.return_value=self.page.url
        first=self.case(['Nhập','css=#input','{{ma_pa}}'])
        second=self.case(['Bấm','css=#save',''])
        self.loc.click.side_effect=RuntimeError('Reported '+private)
        result=self.run_cases(first,second)
        field.fill.assert_called_once_with(private)
        self.assertEqual(result['status'],'Lỗi')
        self.assertTrue(result['protected'])
        self.capture.assert_not_called()
        state=app.api(dict(op='state'))
        self.assertNotIn('secret',state['variables'][0])
        for value in [state,app.rows('runs'),app.project_data('default')[0]]:
            self.assertNotIn(private,json.dumps(value))
            self.assertNotIn(record['secret'],json.dumps(value))
        for book in (app.excel('runs'),qa_variables.export_excel([record])):
            with zipfile.ZipFile(io.BytesIO(book)) as z:
                self.assertNotIn(private.encode(),z.read('xl/worksheets/sheet1.xml'))
        raw=app.backup_request('export')
        preview=app.backup_request('preview',raw)
        app.backup_request('restore',raw,preview['token'])
        self.assertTrue(app.api(dict(op='state'))['variables'][0]['needsValue'])
        with self.assertRaisesRegex(ValueError,'nhập lại'): self.run_cases(first)

    def test_excel_import_atomic(self):
        self.save(value='001234')
        self.save(name='text',value='=literal')
        self.save(name='protected',sensitive=False)
        content=qa_variables.export_excel(app.rows('variables'))
        values=list(qa_variables.import_excel(content))
        self.assertEqual([r['value'] for r in values],['001234','PA001','=literal'])
        data=dict(op='importVariables',env=self.other['id'],content=base64.b64encode(content))
        self.assertEqual(app.api(data)['count'],3)
        with self.assertRaises(ValueError): app.api(data)
        self.assertEqual(app.api(dict(data,update=True))['count'],3)
        book=openpyxl.Workbook()
        book.active.append(qa_variables.HEADERS)
        book.active.append(['new_name','value'])
        book.active.append(['bad name','value'])
        buffer=io.BytesIO()
        book.save(buffer)
        with self.assertRaises(ValueError): app.api(dict(data,content=base64.b64encode(buffer.getvalue())))
        self.assertNotIn('new_name',app.variable_map('default',self.other['id']))
