import base64
import io
import json
import unittest
import zipfile
from contextlib import closing
from unittest.mock import Mock, patch

import openpyxl
import app
from core import variables as qa_variables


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
        self.project_env=app.put('env',dict(name='Stage',project=self.project,url='https://stage-b.example'))['id']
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

    def test_shared_output_omits_secret_inputs(self):
        self.loc.element_handle.return_value.evaluate.return_value=self.env['url']
        self.enterContext(patch.object(app,'secret',side_effect=lambda s,read=False:
                                       '0901234567' if read else 'encrypted'))
        self.save(name='phone',sensitive=True,value='0901234567')
        ids=[]
        suites=[]
        for name,steps in [('Producer',[['Nhập','css=#phone','{{phone}}'],['Lưu biến','css=#code','ticket']]),
                           ('Consumer',[['Nhập','css=#q','{{ticket}}']])]:
            key=self.case(*steps)['id']
            ids.append(key)
            suites.append(app.api(dict(op='saveSuite',name=name,env=self.env['id'],ids=[key]))['id'])
        data=dict(env=self.env['id'],ids=ids,suiteIds=suites,shareVariables=True)
        app.prepare_run(data,'default')
        for code,expected in [('PA-42','PASS 2/2'),('Phone 0901234567','Bỏ qua Consumer'),
                              ('090 123 4567','Bỏ qua Consumer')]:
            self.loc.evaluate.return_value=code
            result=app.run_suites(self.browser,data,(self.env,{},{}))
            self.assertIn(expected,result)
            self.assertNotIn('0901234567',str(app.rows('runs')))
        self.assertEqual(len(app.rows('variables')),1)

    def test_capture_persist_update_edit_and_reuse(self):
        self.save(env=self.other['id'],value='Other env')
        self.save(project=self.project,env=self.project_env,value='Other project')
        step=['Lưu biến','css=#code','ma_pa','8','Dữ liệu kiểm thử']
        producer=self.case(step)
        consumer=self.case(['Nhập','css=#q','{{ma_pa}}'])
        self.loc.evaluate.return_value='DH-01'
        result=self.run_cases(producer)
        self.assertEqual(result['status'],'Đạt',result['error'])
        self.assertEqual(result['metrics'][0]['timeout'],8)
        self.assertNotIn('DH-01',str(result))
        def current(): return app.variable_map('default',self.env['id'])['ma_pa']
        key=current()['id']
        self.assertEqual(current()['value'],'DH-01')
        self.run_cases(consumer)
        self.loc.fill.assert_called_with('DH-01')
        self.save(id=key,value='manual',note='keep')
        self.run_cases(consumer)
        self.loc.fill.assert_called_with('manual')
        self.loc.evaluate.return_value='DH-02'
        self.run_cases(producer,consumer)
        self.loc.fill.assert_called_with('DH-02')
        self.assertEqual((current()['id'],current()['note']),(key,'keep'))
        self.assertEqual(sorted(r['value'] for r in app.rows('variables')),['DH-02','Other env','Other project'])
        data=app.excel('cases',[producer])
        app.api(dict(op='upload',kind='cases',name='test.xlsx',env=self.env['id'],content=base64.b64encode(data)))
        self.assertEqual(app.rows('cases')[0]['steps'],[step])

    def test_failed_capture_keeps_previous_and_blocks_stale_flow(self):
        self.save()
        first=self.case(['Lấy mã thông báo','css=#msg','ma_pa','','Dữ liệu kiểm thử'],
                        ['Bấm','css=#save',''])
        second=self.case(['Nhập','css=#q','{{ma_pa}}'])
        self.loc.evaluate.return_value='Đã tạo DH-42'
        self.loc.click.side_effect=ValueError('failed')
        data=dict(env=self.env['id'],ids=[first['id'],second['id']],flow=dict(name='Flow',stopOnError=False))
        app.prepare_run(data,'default')
        app.run_batch(self.browser,data,(self.env,{},{}))
        self.loc.fill.assert_not_called()
        self.assertEqual(app.rows('runs')[0]['status'],'Bỏ qua')
        self.assertIn('giá trị cũ',app.rows('runs')[0]['reason'])
        self.assertEqual(app.rows('variables')[0]['value'],'PA001')
        self.loc.evaluate.return_value='DH-01 DH-02'
        self.assertEqual(self.run_cases(first)['status'],'Lỗi')
        self.assertEqual(app.rows('variables')[0]['value'],'PA001')
        self.run_cases(second)
        self.loc.fill.assert_called_with('PA001')

    def test_capture_scope_validation(self):
        self.enterContext(patch.object(app,'secret',return_value='ciphertext'))
        self.save(sensitive=True)
        with self.assertRaisesRegex(ValueError,'nhạy cảm'):
            self.run_cases(self.case(['Lưu biến','css=#id','ma_pa','','Dữ liệu kiểm thử']))
        with self.assertRaisesRegex(ValueError,'nhạy cảm'):
            self.run_cases(self.case(['Nhập','css=#q','{{ma_pa}}'],['Lưu biến','css=#q','copy','','Dữ liệu kiểm thử']))
        for step in [['Bấm','OK','','','Dữ liệu kiểm thử'],['Lưu biến','X','id','','unknown']]:
            with self.assertRaises(ValueError): app.validate([step])
        self.assertEqual(len(app.rows('variables')),1)

    def test_failed_temporary_writer_invalidates_stale_value(self):
        cases=[self.case(['Lưu biến','css=#id','code']),
               self.case(['Bấm','css=#fail',''],['Lưu biến','css=#id','code']),
               self.case(['Nhập','css=#q','{{code}}']),
               self.case(['Lưu biến','css=#id','code']),
               self.case(['Nhập','css=#q','{{code}}'])]
        self.loc.evaluate.side_effect=['OLD-1','NEW-2']
        self.loc.click.side_effect=ValueError('failed')
        data=dict(env=self.env['id'],ids=[x['id'] for x in cases],flow=dict(name='Test',stopOnError=False))
        app.prepare_run(data,'default')
        app.run_batch(self.browser,data,(self.env,{},{}))
        self.assertEqual([r['status'] for r in app.rows('runs')[::-1]],['Đạt','Lỗi','Bỏ qua','Đạt','Đạt'])
        self.loc.fill.assert_called_once_with('NEW-2')

    def test_message_code_rejects_incidental_numbers(self):
        for value in ['Đã tạo thành công 1 phản ánh','Đang xử lý 50%','Ngày 28/12/2026','Mã 00123']:
            self.assertEqual(app.steps_api.message_code(value),'')
        self.assertEqual(app.steps_api.message_code('Đã tạo 1 đơn PAKN20261225-000002'),'PAKN20261225-000002')
        self.assertEqual(app.steps_api.capture_value('Mã đơn 00123','Lấy mã số'),'00123')
        self.assertEqual(app.steps_api.capture_value('00123','Lấy mã số'),'00123')
        self.assertEqual(app.steps_api.capture_value('50%','Lấy mã số'),'')
        with self.assertRaisesRegex(ValueError,'nhiều'): app.steps_api.message_code('DH-12 DH-13')

    def test_protected_dependency_rejected_before_browser_launch(self):
        self.enterContext(patch.object(app,'secret',return_value='fake'))
        self.save(name='phone',sensitive=True)
        cases=[self.case(['Nhập','css=#phone','{{phone}}'],['Lưu biến','css=#id','ticket']),
               self.case(['Nhập','css=#q','{{ticket}}'],['Lưu biến','css=#id','last','','Dữ liệu kiểm thử'])]
        ids=[x['id'] for x in cases]
        suites=[app.api(dict(op='saveSuite',env=self.env['id'],ids=[k],name=k))['id'] for k in ids]
        data=dict(env=self.env['id'],ids=ids,suiteIds=suites,shareVariables=True)
        with self.assertRaisesRegex(ValueError,'phiên nhạy cảm'): app.prepare_run(data,'default')
        self.assertFalse(app.rows('runs'))

    def test_static_edit_and_fresh_capture_in_one_flow(self):
        self.save()
        key=app.rows('variables')[0]['id']
        first=self.case(['Lấy mã thông báo','css=#message','ma_moi'])
        second=self.case(['Nhập','css=#query','{{ma_pa}} / {{ma_moi}}'])
        for static,dynamic in [('PA001','DH-42'),('PA002','DH-43')]:
            self.save(id=key,value=static)
            self.loc.evaluate.return_value='Đã tạo '+dynamic
            self.assertEqual(self.run_cases(first,second)['status'],'Đạt')
            self.loc.fill.assert_called_with(static+' / '+dynamic)
            self.assertEqual([(r['name'],r['value']) for r in app.rows('variables')],[('ma_pa',static)])
        with self.assertRaisesRegex(ValueError,'cần biến ma_moi'):
            self.run_cases(second)

    def test_scope_usage_and_live_edit(self):
        self.save()
        record=app.rows('variables')[0]
        self.save(env=self.other['id'],value='PA002')
        self.save(project=self.project,env=self.project_env,value='PA003')
        with self.assertRaises(ValueError): self.save(id=record['id'],project=self.project,env=self.project_env)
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
        for action,query in [('Lấy mã thông báo','css=#msg'),('Lấy ID từ URL','/orders/')]:
            with self.assertRaisesRegex(ValueError,'trùng tên'):
                self.run_cases(self.case([action,query,'ma_pa']))
            with self.assertRaises(ValueError):
                app.validate([[action,query,'user']])
        for path in ['orders/','/orders','/orders/*','/orders/?token=','https://other/']:
            with self.assertRaises(ValueError):
                app.validate([['Lấy ID từ URL',path,'order']])
        with self.assertRaisesRegex(ValueError,'trùng tên'): self.save(name='dynamic')

    def test_dynamic_locator_scope_excel_and_usage(self):
        self.save(name='order_id',value='A-1')
        record=app.rows('variables')[0]
        self.save(name='order_id',value='B-1',project=self.project,env=self.project_env)
        self.save(name='order_id',value='A-2',env=self.other['id'])
        query='role=link|{{order_id}}'
        case=self.case(['Bấm',query,''])
        self.assertEqual(self.run_cases(case)['status'],'Đạt')
        self.page.get_by_role.assert_called_with('link',name='A-1',exact=True)
        self.assertEqual(app.preview_variables(query,self.project,self.project_env),{'order_id':'B-1'})
        self.assertEqual(app.preview_variables(query,'default',self.other['id']),{'order_id':'A-2'})
        self.save(id=record['id'],name='order_id',value='A-3')
        self.assertTrue(app.run_summaries()[0]['changed'])
        self.assertEqual(self.run_cases(case)['status'],'Đạt')
        self.page.get_by_role.assert_called_with('link',name='A-3',exact=True)
        self.assertEqual(app.rows('runs')[0]['steps'][0][1],query)
        with self.assertRaisesRegex(ValueError,'đang sử dụng'):
            app.api(dict(op='deleteVariable',env=self.env['id'],id=record['id']))
        content=base64.b64encode(app.excel('cases',[case])).decode()
        app.api(dict(op='upload',kind='cases',env=self.env['id'],name='Cases.xlsx',content=content))
        self.assertEqual(len(app.rows('cases')),2)
        self.assertEqual(app.rows('cases')[0]['steps'][0][1],query)

    def test_locator_flow_and_restrictions(self):
        for q in ['{{pass}}','label={{user}}','role={{role}}|X','{{id}','css=[data-code={{code}}]','//a[{{code}}]']:
            with self.assertRaises(ValueError,msg=q): app.validate([['Bấm',q,'']])
        self.enterContext(patch.object(app,'secret',return_value='ciphertext'))
        self.save(name='hidden',sensitive=True)
        with self.assertRaisesRegex(ValueError,'nhạy cảm'):
            app.api(dict(op='check',env=self.env['id'],query='{{hidden}}'))
        with self.assertRaisesRegex(ValueError,'nhạy cảm'):
            self.run_cases(self.case(['Thấy','{{hidden}}','']))
        first=self.case(['Lưu biến','css=#code','code'])
        second=self.case(['Bấm','role=link|{{code}}',''])
        self.loc.evaluate.return_value='INV-42'
        with self.assertRaisesRegex(ValueError,'cần biến code'): self.run_cases(second,first)
        self.assertEqual(self.run_cases(first,second)['status'],'Đạt')
        self.page.get_by_role.assert_called_with('link',name='INV-42',exact=True)
        with self.assertRaisesRegex(ValueError,'cần biến code'): self.run_cases(second)
        with self.assertRaisesRegex(ValueError,'cần biến code'):
            self.run_cases(self.case(['Lưu biến','{{code}}','code']))

    def test_last_locator_read_survives_final_timeout(self):
        stop=Mock()
        stop.wait.return_value=False
        steps=app.steps_api
        self.loc.evaluate.side_effect=['Đã lưu',steps.BrowserTimeout('Timeout'),steps.BrowserTimeout('Timeout')]
        with self.assertRaisesRegex(steps.Mismatch,'Đã lưu'):
            steps.read_until(self.loc,'Bằng','Sai',1,stop)
        with self.assertRaises(steps.BrowserTimeout):
            steps.read_until(self.loc,'Bằng','Sai',1,stop)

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
