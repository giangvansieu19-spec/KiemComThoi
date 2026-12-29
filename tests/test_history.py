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
        self.capture=self.enterContext(patch.object(app,'capture',return_value={}))
        self.browser=Mock()
        self.page=self.browser.new_context.return_value.new_page.return_value
        for factory in (self.page.get_by_text,self.page.locator,self.page.get_by_label,self.page.get_by_role):
            factory.return_value.filter.return_value=factory.return_value
        self.env=dict(id='demo',url='http://localhost/demo',name='Demo')
        app.put('env',self.env)

    def test_material_dependent_dropdowns(self):
        steps=[['Bấm','css=.mat-dialog-content mat-select[formcontrolname=tagParent]',''],
               ['Chọn','role=option|Cây xanh','Cây xanh'],
               ['Bấm','css=.mat-dialog-content mat-select[formcontrolname=tag]',''],
               ['Chọn','role=option|Cây bật gốc ngã','']]
        first,second=Mock(),Mock()
        for option in (first,second):
            option.evaluate.return_value='option'
            option.filter.return_value=option
        first.and_.return_value.count.return_value=1
        self.page.get_by_role.side_effect=lambda role,name,exact: {
            'Cây xanh':first,'Cây bật gốc ngã':second}[name]
        case=dict(id='dependent',name='Dropdown',steps=app.validate(steps))
        result=app.run_case(self.browser,case,(self.env,{},{}))
        self.assertEqual(result['status'],'Đạt',result['error'])
        self.assertEqual(self.page.locator.return_value.click.call_count,2)
        first.and_.return_value.click.assert_called_once()
        second.click.assert_called_once()
        first.select_option.assert_not_called()
        second.select_option.assert_not_called()

    def test_choose_native_and_wrong_label(self):
        loc=Mock()
        loc.evaluate.return_value='native'
        app.choose_option(self.page,loc,'42',10)
        self.assertEqual(loc.select_option.call_args.kwargs['value'],'42')
        loc.evaluate.return_value='option'
        loc.and_.return_value.count.return_value=0
        with self.assertRaisesRegex(ValueError,'không khớp'):
            app.choose_option(self.page,loc,'Sai tên',10)
        loc.and_.return_value.click.assert_not_called()
        loc.click.assert_not_called()

    def test_choose_material_trigger(self):
        loc=Mock()
        loc.evaluate.side_effect=['trigger','mat-select-2-panel','trigger','mat-select-2-panel']
        loc.get_attribute.side_effect=['false','true']
        for _ in range(2): app.choose_option(self.page,loc,'Cây xanh',10)
        loc.click.assert_called_once()
        self.page.locator.assert_called_with('css=[id="mat-select-2-panel"]')
        panel=self.page.locator.return_value
        panel.get_by_role.assert_called_with('option',name='Cây xanh',exact=True)
        self.assertEqual(panel.get_by_role.return_value.click.call_count,2)

    def test_locator_ranking(self):
        hit=Mock()
        hit.count.return_value=1
        hit.evaluate.return_value=True
        wrong=Mock()
        wrong.count.return_value=1
        wrong.evaluate.return_value=False
        ambiguous=Mock()
        ambiguous.count.return_value=2
        element=Mock()
        scoped="xpath=//section[@id='inbox']//button[normalize-space(.)='Save']"
        absolute='css=html > body > button:nth-of-type(2)'
        with patch.object(app,'target',side_effect=[ambiguous]*13+[wrong,hit]):
            options=app.verified_locators(self.page,element,['Save']*13+['Cancel',scoped,absolute])
        self.assertEqual(options,[scoped])
        with patch.object(app,'target',side_effect=[ambiguous,hit]):
            self.assertEqual(app.verified_locators(self.page,element,['Save',absolute]),[absolute])
        sidebar='css=#sidebar_menu > div > div > span:nth-of-type(5) > a'
        self.assertTrue(app.positional_locator(sidebar))
        self.assertTrue(app.positional_locator('xpath=//div/span[5]/a'))
        self.assertFalse(app.positional_locator(scoped))
        with patch.object(app,'target',return_value=hit) as find:
            self.assertEqual(app.verified_locators(self.page,element,[sidebar,scoped]),[scoped])
            find.assert_called_once_with(self.page,scoped)

    def test_angular_scope_requires_unique_button(self):
        scope='css=app-list-accept-petition button'
        fallback='css=html > body > app-root > div:nth-of-type(1) > button'
        element=Mock()
        loc=self.page.locator.return_value
        loc.evaluate.return_value=True
        loc.count.return_value=1
        self.assertEqual(app.verified_locators(self.page,element,[scope,fallback]),[scope])
        self.assertFalse(app.positional_locator(scope))
        loc.count.side_effect=[2,2,1]
        self.assertEqual(app.verified_locators(self.page,element,[scope,fallback]),[fallback])
        self.assertTrue(app.positional_locator(fallback))

    def test_visible_add_button(self):
        query='css=app-list-accept-petition button.btn-add:has(mat-icon[svgicon="icon_vnpt_add_circle_outline"])'
        element=Mock()
        loc=self.page.locator.return_value
        loc.count.side_effect=[2,1,1,2,2,2,1]
        loc.evaluate.side_effect=[True,True,False]
        self.assertEqual(app.verified_locators(self.page,element,[query]),[query+':visible'])
        self.assertEqual(app.verified_locators(self.page,element,[query]),[])
        self.assertEqual(app.verified_locators(self.page,element,[query]),[])

    def test_check_ambiguity(self):
        loc=self.page.locator.return_value
        visible=loc.filter.return_value=Mock()
        loc.count.return_value=2
        visible.count.return_value=1
        request=dict(op='check',query='css=button',action='Bấm')
        def check():
            return app.inspect_page(self.page,self.env,request,False)
        self.assertEqual(check(),dict(visible=True,count=2,visibleCount=1))
        self.assertIs(app.action_target(self.page,'css=button','Bấm'),visible)
        self.assertIs(app.action_target(self.page,'css=button','Chờ biến mất'),loc)
        request['action']='Chờ biến mất'
        self.assertFalse(check()['visible'])
        request['action']='Thấy'
        visible.count.return_value=0
        self.assertFalse(check()['visible'])
        visible.count.return_value=2
        visible.evaluate_all.return_value=2
        self.page.is_closed.return_value=False
        with patch.object(app,'pick_element',return_value={'options':['css=#chosen']}) as pick:
            self.assertEqual(check(),dict(matched=2,options=['css=#chosen']))
            pick.assert_called_once_with(self.page,'Thấy')
            visible.evaluate_all.assert_called_once()
            self.page.evaluate.assert_called_with('window.__qaPicker(false)')

    def test_editor_reuses_tab(self):
        import time
        from unittest.mock import MagicMock
        self.enterContext(patch.object(app,'editor',None))
        self.enterContext(patch.object(app,'stop',app.threading.Event()))
        manager=MagicMock()
        launch=manager.__enter__.return_value.chromium.launch
        browser=launch.return_value
        page=browser.new_page.return_value
        page.is_closed.return_value=False
        page.locator.return_value.count.return_value=1
        page.locator.return_value.is_visible.return_value=True
        self.enterContext(patch.object(app,'sync_playwright',return_value=manager))
        picks=self.enterContext(patch.object(app,'pick_element',side_effect=[
            dict(options=['css=#first']),dict(options=['css=#second'])]))
        def inspect(op,key=''):
            reply=app.api(dict(op=op,env='demo',editorKey=key,query='css=#second'))
            for _ in range(200):
                status=app.api(dict(op='inspectStatus',token=reply['token']))
                if not status['busy']: return reply['editorKey'],status['result']
                time.sleep(.01)
            self.fail('Editor did not finish')
        self.addCleanup(app.close_editor)
        key,first=inspect('pick')
        self.assertEqual(first['options'],['css=#first'])
        app.api(dict(op='save',kind='cases',name='Case',env='demo',steps=[['Thấy','Title','']]))
        self.assertEqual(inspect('pick',key),(key,dict(options=['css=#second'])))
        self.assertEqual(inspect('check',key),(key,dict(count=1,visible=True)))
        self.assertEqual(picks.call_count,2)
        launch.assert_called_once()
        browser.new_page.assert_called_once()
        page.goto.assert_called_once_with(self.env['url'],wait_until='domcontentloaded')
        browser.close.assert_not_called()
        tab=dict(env='demo',editorKey=key)
        self.assertFalse(app.api(dict(tab,op='editorStatus',env='another'))['active'])
        self.assertFalse(app.api(dict(tab,op='endEditor',editorKey='wrong'))['active'])
        self.assertTrue(app.api(dict(tab,op='editorStatus'))['active'])
        self.assertFalse(app.api(dict(tab,op='endEditor'))['active'])
        for _ in range(100):
            if browser.close.called: break
            time.sleep(.01)
        browser.close.assert_called_once()

    def batch(self,flow=True,halt=True):
        ids=[]
        for name in ('Login','Inbox','Submit'):
            case=app.put('cases',dict(name=name,envId='demo',steps=[['Thấy',name,'']]))
            ids.append(case['id'])
        data=dict(ids=ids,env='demo')
        if flow: data['flow']=dict(name='Test',stopOnError=halt)
        app.check_run(data,'default')
        with patch.object(app,'stop',app.threading.Event()):
            return app.run_batch(self.browser,data,(self.env,{},{}))

    def test_shared_session(self):
        self.assertIn('PASS 3/3',self.batch())
        self.browser.new_context.assert_called_once()
        self.browser.new_context.return_value.new_page.assert_called_once()
        self.browser.new_context.return_value.close.assert_called_once()
        self.page.goto.assert_called_once_with(self.env['url'],wait_until='domcontentloaded')
        runs=app.run_summaries()[::-1]
        self.assertEqual([r['name'] for r in runs],['Login','Inbox','Submit'])
        self.assertEqual([r['position'] for r in runs],[1,2,3])
        self.assertEqual(len({r['batch'] for r in runs}),1)
        self.assertTrue(all('Đạt 3/3' in r['flowResult'] for r in runs))
        import io
        sheet=app.openpyxl.load_workbook(io.BytesIO(app.excel('runs'))).active
        self.assertEqual(sheet['I2'].value,'Test')
        self.assertEqual(sheet['J2'].value,3)
        self.assertEqual(sheet['E2'].value,'PASS')
        self.assertEqual(sheet['K2'].value,'PASS · PASS 3/3 · FAIL 0 · NOT RUN 0')

    def test_independent_sessions(self):
        self.assertIsNone(self.batch(flow=False))
        self.assertEqual(self.browser.new_context.call_count,3)
        self.assertEqual(self.page.goto.call_count,3)
        self.assertTrue(all('batch' not in r for r in app.rows('runs')))

    def test_flow_failure(self):
        self.page.goto.side_effect=ValueError('offline')
        self.assertIn('NOT RUN 2',self.batch())
        self.assertEqual(len(app.rows('runs')),1)
        self.assertIn('PASS 2/3 · FAIL 1',self.batch(halt=False))
        self.assertEqual(self.browser.new_context.return_value.close.call_count,2)

    def test_case_order_scope_and_edit(self):
        steps=[['Thấy','Title','']]
        def create(name,env='demo',project='default'):
            return app.put('cases',dict(name=name,envId=env,project=project,steps=steps))['id']
        a,b=create('A'),create('B')
        other=create('Other',project='other')
        prod=create('Prod',env='prod')
        suite=app.api(dict(op='saveSuite',env='demo',name='Flow',ids=[b,a],priority='Cao'))
        order=dict(op='orderCases',env='demo',ids=[a,b])
        app.api(order)
        for bad in ([b],[b,b],[b,other],[b,prod]):
            with self.assertRaises(ValueError): app.api(dict(order,ids=bad))
        app.api(dict(op='save',kind='cases',id=a,name='Edited',env='demo',steps=steps))
        self.assertEqual([app.get('cases',key).get('order') for key in (a,b,other,prod)],[1,2,None,None])
        self.assertEqual(app.get('suites',suite['id'])['ids'],[b,a])

    def test_ordered_suite_execution(self):
        ids=[app.put('cases',dict(name=name,envId='demo',steps=[['Thấy',name,'']]))['id']
             for name in ('Login','Inbox')]
        def create(name,priority,cases):
            return app.api(dict(op='saveSuite',env='demo',name=name,ids=cases,priority=priority))['id']
        a=create('A','Cao',ids[:1])
        b=create('B','Thấp',ids)
        order=dict(op='orderSuites',env='demo',ids=[b,a])
        app.api(order)
        app.api(dict(op='saveSuite',env='demo',id=a,name='A2',ids=ids[:1],priority='Trung bình'))
        self.assertEqual([s['id'] for s in app.ordered_suites('default','demo')],[b,a])
        for bad in ([a],[a,a],[a,'invalid']):
            with self.assertRaises(ValueError): app.api(dict(order,ids=bad))
        with self.assertRaises(ValueError): create('C','invalid',ids)
        data=dict(env='demo',suiteIds=[a,b],ids=ids+ids[:1])
        app.prepare_run(data,'default')
        self.assertEqual([s['name'] for s in data['suiteQueue']],['B','A2'])
        self.page.goto.side_effect=[ValueError('offline'),None]
        with patch.object(app,'stop',app.threading.Event()):
            summary=app.run_suites(self.browser,data,(self.env,{},{}))
        self.assertIn('PASS 1/2',summary)
        self.assertEqual(self.browser.new_context.call_count,2)
        self.assertEqual(self.browser.new_context.return_value.close.call_count,2)
        self.assertEqual(app.job['skipped'],1)
        self.assertEqual(app.job['completed'],3)
        runs=app.rows('runs')[::-1]
        self.assertEqual([(r['suiteId'],r['flowStatus']) for r in runs],[(b,'Lỗi'),(a,'Đạt')])
        self.assertNotEqual(runs[0]['batch'],runs[1]['batch'])

    def test_suite_queue_scope_and_variables(self):
        suites=[]
        ids=[]
        for name,step in [('Store',['Lưu biến','Code','id']),('Use',['Nhập','Search','{{id}}'])]:
            key=app.put('cases',dict(name=name,envId='demo',steps=[step]))['id']
            ids.append(key)
            suites.append(app.api(dict(op='saveSuite',name=name,env='demo',ids=[key]))['id'])
        request=dict(env='demo',suiteIds=suites,ids=ids)
        with self.assertRaisesRegex(ValueError,'cần biến id'): app.prepare_run(dict(request),'default')
        other=app.put('env',dict(name='Other',url='https://other.example'))
        with self.assertRaises(ValueError): app.prepare_run(dict(request,env=other['id']),'default')
        with self.assertRaises(ValueError): app.prepare_run(dict(request),app.uid())
        with self.assertRaises(ValueError): app.prepare_run(dict(request,ids=ids[::-1]),'default')
        with self.assertRaises(ValueError): app.prepare_run(dict(request,suiteIds=suites[:1]*2),'default')
        shared=dict(request,shareVariables=True)
        app.prepare_run(shared,'default')
        self.page.url=self.env['url']
        self.page.get_by_text.return_value.evaluate.return_value='PA-123'
        self.assertIn('PASS 2/2',app.run_suites(self.browser,shared,(self.env,{},{})))
        self.page.get_by_text.return_value.fill.assert_called_once_with('PA-123')
        self.assertEqual(self.browser.new_context.call_count,2)
        self.assertEqual(app.rows('variables'),[])
        with self.assertRaisesRegex(ValueError,'cần biến id'):
            app.prepare_run(dict(request,shareVariables=True,ids=ids[1:],suiteIds=suites[1:]),'default')
        repeat=app.api(dict(op='saveSuite',name='Repeat',env='demo',ids=ids[:1]))['id']
        with self.assertRaisesRegex(ValueError,'tránh ghi đè'):
            app.prepare_run(dict(shared,suiteIds=suites+[repeat],ids=ids+ids[:1]),'default')

    def test_failed_suite_skips_only_dependants(self):
        ids=[]
        suites=[]
        for name,steps in [('A',[['Lưu biến','Code','id'],['Bấm','Fail','']]),
                           ('B',[['Thấy','role=link|{{id}}',''],['Lưu biến','Next','second']]),
                           ('C',[['Nhập','Search','{{second}}']]),('D',[['Thấy','Ready','']])]:
            key=app.put('cases',dict(name=name,envId='demo',steps=steps))['id']
            ids.append(key)
            suites.append(app.api(dict(op='saveSuite',name=name,env='demo',ids=[key]))['id'])
        request=dict(env='demo',suiteIds=suites,ids=ids,shareVariables=True)
        app.prepare_run(request,'default')
        self.page.url=self.env['url']
        self.page.get_by_text.return_value.evaluate.return_value='PA-123'
        self.page.get_by_text.return_value.click.side_effect=ValueError('failed')
        summary=app.run_suites(self.browser,request,(self.env,{},{}))
        self.assertIn('PASS 1/4 · FAIL 1',summary)
        self.assertIn('B (thiếu id)',summary)
        self.assertIn('C (thiếu second)',summary)
        self.assertEqual(app.job['skipped'],2)
        self.assertEqual([(x['flowName'],x['status']) for x in app.rows('runs')],
                         [('D','Đạt'),('C','Bỏ qua'),('B','Bỏ qua'),('A','Lỗi')])
        self.assertEqual(self.browser.new_context.call_count,2)

    def test_saved_suite_scope(self):
        case=app.put('cases',dict(name='Login',envId='demo',steps=[]))
        data=dict(op='saveSuite',name='Test',env='demo',ids=[case['id']],account='ignored')
        suite=app.api(data)
        self.assertNotIn('account',suite)
        self.assertTrue(suite['stopOnError'])
        other=app.put('env',dict(name='Other',url='https://example.org'))
        with self.assertRaises(ValueError): app.api(dict(data,env=other['id']))
        project=app.put('projects',dict(name='Other'))
        with self.assertRaises(ValueError): app.api(dict(data,project=project['id']))
        self.assertFalse(app.api(dict(op='state',project=project['id']))['suites'])
        app.api(dict(data,id=suite['id'],name='Changed'))
        self.assertEqual(app.rows('suites')[0]['name'],'Changed')
        app.api(dict(op='deleteSuite',id=suite['id'],env='demo'))
        self.assertFalse(app.rows('suites'))
        self.assertEqual(len(app.rows('cases')),1)

    def execute(self):
        case=dict(id='sample',name='Demo',steps=[
            ['Thấy','Title',''],['Bằng','Total','42'],['Bấm','OK','']])
        app.run_case(self.browser,case,(self.env,{},{}))
        summary=app.api(dict(op='state'))['runs'][0]
        for key in ('metrics','steps','error'):
            self.assertNotIn(key,summary)
        self.assertNotIn('runs',app.api(dict(op='progress')))
        return app.api(dict(op='runDetail',id=summary['id']))['run']

    def test_stop_during_wait_never_clicks_or_passes(self):
        for playback in [(0,0),(2,0)]:
            case=app.put('cases',dict(name='Stop',envId='demo',steps=[
                ['Chờ cố định','','30'],['Bấm','Submit','']]))
            event=app.threading.Event()
            with patch.object(app,'stop',event),patch.object(self.page,'wait_for_timeout',side_effect=lambda _:event.set()):
                data=dict(ids=[case['id']],flow=dict(name='Stop',stopOnError=True),watch=bool(playback[0]),delay=2,hold=0)
                summary=app.run_batch(self.browser,data,(self.env,{},{}))
            self.assertIn('STOPPED · PASS 0/1',summary)
            run=app.rows('runs')[0]
            self.assertEqual(run['status'],'Đã dừng')
            self.assertEqual([m['status'] for m in run['metrics']],['Đã dừng','Chưa chạy'])
            self.page.get_by_text.return_value.click.assert_not_called()
            self.capture.assert_not_called()

    def test_excel_requires_unique_key_and_preserves_empty_value(self):
        from io import BytesIO
        book=app.openpyxl.Workbook()
        for pair in [('Key','Value'),('A','old'),('B',None),('A','new'),('C',0)]:
            book.active.append(pair)
        file=BytesIO()
        book.save(file)
        def read(key):
            with patch.object(app,'DATA') as folder:
                folder.__truediv__.return_value=BytesIO(file.getvalue())
                return app.read_source({'file':'demo.xlsx'},key)
        with self.assertRaisesRegex(ValueError,'dòng 2 và 4'): read('A')
        self.assertEqual(read('B'),'')
        self.assertEqual(read('C'),'0')
        with self.assertRaisesRegex(ValueError,'Không có khóa'): read('D')

    def test_watch(self):
        self.assertEqual(app.playback_options({}),(0,0))
        self.assertEqual(app.playback_options(dict(hidden=True,watch=True)),(0,0))
        self.assertEqual(app.playback_options(dict(watch=True)),(2,15))
        case=dict(id='demo',name='Demo',steps=[['Thấy','Home',''],['Bấm','OK','']])
        with patch.object(app,'stop') as stop:
            stop.is_set.return_value=False
            app.run_case(self.browser,case,(self.env,{},{}),(2,15))
            self.assertEqual(self.page.wait_for_timeout.call_count,40)
            stop.wait.assert_called_once_with(15)
            self.page.wait_for_timeout.reset_mock()
            stop.reset_mock()
            self.page.get_by_text.return_value.wait_for.side_effect=RuntimeError('Timeout')
            app.run_case(self.browser,case,(self.env,{},{}),(1,30))
            self.assertEqual(app.rows('runs')[0]['status'],'Lỗi')
            self.assertEqual(self.page.wait_for_timeout.call_count,10)
            stop.wait.assert_called_once_with(30)

    def test_waits(self):
        steps=[['Chờ tải trang','',''],['Chờ chuyển trang','**/home**','','90'],
               ['Chờ hiển thị','Ready','','12'],['Chờ biến mất','Loading',''],
               ['Chờ có thể bấm','Save',''],['Chờ cố định','','2'],['Thấy','Home','']]
        case=dict(name='Wait',id='wait',steps=app.validate(steps))
        with patch.object(app,'stop') as stop:
            stop.is_set.return_value=False
            app.run_case(self.browser,case,(self.env,{},{}))
            stop.wait.assert_not_called()
        metrics=app.rows('runs')[0]['metrics']
        self.assertEqual([m['timeout'] for m in metrics],[60,90,12,30,30,2,30])
        self.assertTrue(all(m['status']=='Đạt' for m in metrics))
        self.page.wait_for_load_state.assert_called_once_with('load')
        self.page.wait_for_url.assert_called_once_with('**/home**',wait_until='commit')
        self.assertEqual(self.page.wait_for_timeout.call_count,20)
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

    def test_report_selection(self):
        for key,env,pid in [('first','demo','default'),('other','demo','another'),('live','prod','default')]:
            app.put('runs',dict(id=key,name=key,envId=env,project=pid,status='Đạt'))
        request=dict(project='default',env='demo',ids=['first'])
        import openpyxl
        from io import BytesIO
        sheet=openpyxl.load_workbook(BytesIO(app.export_history(request))).active
        self.assertEqual(sheet.max_row,2)
        self.assertEqual(sheet['B2'].value,'first')
        for ids in [[],['first','first'],['other'],['live'],['deleted']]:
            with self.assertRaises(ValueError): app.export_history(dict(request,ids=ids))

    def test_notes_roundtrip_and_status(self):
        steps=[['Thấy','Home',''],['Bấm','OK','']]
        data=dict(op='save',kind='cases',env='demo',name='Notes',steps=steps)
        key=app.api(data)['id']
        app.run_case(self.browser,app.get('cases',key),(self.env,{},{}))
        notes=[dict(at=0,text='Kiểm tra'),dict(at=1,text='=1+1'),
               dict(at=1,text='Dòng 1\nDòng 2'),dict(at=2,text='Hoàn tất')]
        app.api(dict(data,id=key,notes=notes))
        self.assertFalse(app.run_summaries()[0]['changed'])
        case=app.get('cases',key)
        self.assertEqual(case['notes'],notes)
        content=app.base64.b64encode(app.excel('cases',[case]))
        app.api(dict(op='upload',kind='cases',env='demo',name='notes.xlsx',content=content))
        restored=app.rows('cases')[0]
        self.assertNotEqual(restored['id'],key)
        self.assertEqual(restored['notes'],notes)
        self.assertEqual(restored['steps'],steps)
        for note in [dict(at=3,text='test'),dict(at=-1,text='test'),dict(at=0,text=' ')]:
            with self.assertRaises(ValueError): app.api(dict(data,id=key,notes=[note]))
        self.assertEqual(len(app.rows('runs')[0]['metrics']),2)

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
        app.put('settings',dict(id='timeouts',element=1,load=30,url=30))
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

    def test_flow_variables(self):
        page=self.page
        page.get_by_text.return_value.evaluate.side_effect=['','PA-10']
        variables={}
        def run(steps,scope=None):
            case=dict(id='v',name='Variables',steps=app.validate(steps))
            return app.run_case(self.browser,case,(self.env,{},{}),variables=scope)
        first=run([['Lưu biến','Code','code']],variables)
        self.assertEqual(first['status'],'Đạt')
        self.assertNotIn('PA-10',str(first))
        steps=[['Nhập','css=#q','Tìm {{code}}']]
        self.assertEqual(run(steps,variables)['status'],'Đạt')
        page.locator.return_value.fill.assert_called_once_with('Tìm PA-10')
        self.assertEqual(run(steps)['failureGroup'],'Lỗi cấu hình')
        page.locator.return_value.fill.assert_called_once()
        self.assertEqual(steps[0][2],'Tìm {{code}}')
        for key in ('pass','user','two words',''):
            with self.assertRaises(ValueError): app.validate([['Lưu biến','Code',key]])

    def test_variables_require_ordered_flow(self):
        ids=[]
        for action in [['Lưu biến','Code','code'],['Nhập','css=#q','{{code}}']]:
            ids.append(app.put('cases',dict(name='Test',envId='demo',steps=[action]))['id'])
        data=dict(env='demo',ids=ids)
        with self.assertRaisesRegex(ValueError,'cần biến code'): app.check_run(data,'default')
        data['flow']=dict(name='Test',stopOnError=True)
        app.check_run(data,'default')
        self.page.get_by_text.return_value.evaluate.return_value='PA-25'
        self.assertIn('PASS 2/2',app.run_batch(self.browser,data,(self.env,{},{})))
        self.page.locator.return_value.fill.assert_called_once_with('PA-25')
        ids.reverse()
        with self.assertRaisesRegex(ValueError,'cần biến code'): app.check_run(data,'default')

    def test_new_checks(self):
        loc=self.page.locator.return_value
        loc.evaluate.side_effect=['Đang xử lý','Hoàn tất','Đã lưu thành công','Bật','Khóa','Đã tích']
        loc.count.return_value=2
        steps=[[a,'css=.item',v] for a,v in [('Bằng','Hoàn tất'),('Chứa','thành công'),
               ('Được bật',''),('Bị vô hiệu hóa',''),('Đã tích chọn',''),('Số lượng','2')]]
        case=dict(id='c',name='Check',steps=app.validate(steps))
        run=app.run_case(self.browser,case,(self.env,{},{}))
        self.assertEqual(run['status'],'Đạt',run['error'])
        self.assertEqual(run['metrics'][-1]['actual'],'2')
        self.assertEqual(run['metrics'][1]['actual'],'Đã lưu thành công')
        content=app.base64.b64encode(app.excel('cases',[case]))
        app.api(dict(op='upload',kind='cases',env='demo',name='checks.xlsx',content=content))
        self.assertEqual(app.rows('cases')[0]['steps'],steps)
        loc.click.assert_not_called()
        with self.assertRaises(ValueError): app.validate([['Chứa','Code',' ']])
        with self.assertRaises(ValueError): app.validate([['Số lượng','Code','-1']])

    def test_upload_buffer(self):
        files=app.steps_api.attachments([dict(key='doc',name='test.txt',content='YWJj')])
        self.assertEqual(files['doc']['buffer'],b'abc')
        case=dict(id='u',name='Upload',steps=[['Tải tệp lên','css=#file','doc']])
        self.page.url='https://other.example/'
        run=app.run_case(self.browser,case,(self.env,{},{}),files=files)
        self.assertEqual(run['failureGroup'],'Lỗi cấu hình')
        self.page.locator.return_value.set_input_files.assert_not_called()
        self.page.url=self.env['url']
        run=app.run_case(self.browser,case,(self.env,{},{}),files=files)
        self.assertEqual(run['status'],'Đạt')
        self.page.locator.return_value.set_input_files.assert_called_once_with(files['doc'])
        self.assertNotIn('YWJj',str(run))
        with self.assertRaises(ValueError):
            app.steps_api.attachments([dict(key='doc',name='../test.txt',content='YWJj')])

    def test_relative_url(self):
        base='https://staging.example/demo'
        path='/vi/tiep-nhan-phan-anh'
        target,match=app.url_wait_target(base,path)
        self.assertEqual(target,'https://staging.example'+path)
        self.assertTrue(match(target+'/?id=1#tab'))
        for other in (target+'-khac',target+'/detail','https://prod.example'+path,'about:blank'):
            self.assertFalse(match(other))
        _,specific=app.url_wait_target(base,path+'?page=2#tab')
        self.assertTrue(specific(target+'?page=2#tab'))
        self.assertFalse(specific(target+'?page=1#tab'))
        self.assertFalse(specific(target+'?page=2#other'))
        self.assertEqual(app.url_wait_target(base,target),(target,target))

    def test_url_id_pattern(self):
        base='https://shop.example/'
        for path in ('/orders/*/edit','https://shop.example/orders/*/edit'):
            _,match=app.url_wait_target(base,path)
            self.assertTrue(match(base+'orders/A-123/edit?view=one'))
            for url in [base+'orders//edit',base+'orders/a/b/edit','https://prod.example/orders/a/edit']:
                self.assertFalse(match(url))
        _,match=app.url_wait_target(base,'/orders/*?tab=open#info')
        self.assertTrue(match(base+'orders/123?tab=open#info'))
        self.assertFalse(match(base+'orders/123?tab=closed#info'))
        self.assertFalse(match(base+'orders/123?tab=open#other'))
        self.assertEqual(app.url_wait_target(base,'**/home**')[1],'**/home**')

    def test_url_failure_comparison(self):
        case=dict(id='sample',name='Go',steps=[['Chờ chuyển trang','/home','']])
        self.page.url='http://localhost/login?code=private#private'
        self.page.wait_for_url.side_effect=RuntimeError('Timeout 30000ms '+self.page.url)
        run=app.run_case(self.browser,case,(self.env,{},{}))
        self.assertEqual(run['metrics'][0]['expected'],'http://localhost/home')
        self.assertEqual(run['metrics'][0]['actual'],'http://localhost/login?…#…')
        self.assertNotIn('private',run['error'])

    def test_no_stale_frame_on_navigation_error(self):
        case=dict(id='sample',name='Go',steps=[['Bấm','Save',''],['Chờ chuyển trang','**/done','']])
        self.page.wait_for_url.side_effect=RuntimeError('Timeout')
        app.run_case(self.browser,case,(self.env,{},{}))
        self.assertEqual(self.capture.call_args.args[2:],(None,'Chờ chuyển trang','**/done',2))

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
        self.page.get_by_text.return_value.evaluate.return_value='42'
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
        target=app.api(dict(op='save',kind='env',project=pid,name='Demo',url='https://demo.example.org'))['id']
        with self.assertRaises(ValueError):
            app.api(dict(op='moveCase',id='sample',destination=pid,env='demo'))
        app.api(dict(op='moveCase',id='sample',destination=pid,env=target))
        self.assertEqual(state()['cases'][0]['envId'],target)
        for kind in ('cases','runs','bugs'):
            self.assertEqual(len(state()[kind]),1)
            self.assertEqual(app.api(dict(op='state'))[kind],[])
        with self.assertRaises(ValueError):
            app.api(dict(op='save',kind='cases',env='demo',project=pid,name='New',steps=[['Thấy','Home','']]))
        app.api(dict(op='save',kind='cases',env=target,project=pid,name='New',steps=[['Thấy','Home','']]))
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
