"""Local-only browser checks. Run with python -m unittest tests.test_picker_browser."""
import unittest
from unittest.mock import patch
from playwright.sync_api import sync_playwright, Error
import app


BUTTON='''<button class="mat-focus-indicator btn-add button-primary-hover mat-button mat-button-base ng-star-inserted">
<span class="mat-button-wrapper"><mat-icon role="img" aria-label="Open-menu" svgicon="icon_vnpt_add_circle_outline">
<svg width="24" height="24"><rect width="24" height="24"/></svg></mat-icon></span>
<div class="mat-ripple mat-button-ripple"></div><div class="mat-button-focus-overlay"></div></button>'''
QUERY='css=app-list-accept-petition button.btn-add:has(mat-icon[svgicon="icon_vnpt_add_circle_outline"])'


class BrowserPicker(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pw=cls.enterClassContext(sync_playwright())
        cls.browser=pw.chromium.launch(channel='chrome',headless=True)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.page=self.browser.new_page()
        self.addCleanup(self.page.close)
        self.page.set_default_timeout(1800)
        self.page.route('**/*',lambda r:r.abort())
        self.enterContext(patch.object(app,'job',{}))
        self.enterContext(patch.object(app,'wait_settings',return_value={'load':2}))

    def load(self,content):
        self.page.set_content('<app-list-accept-petition>'+content+'</app-list-accept-petition>')
        self.page.add_script_tag(content=app.picker_script())
        self.page.evaluate("window.clicked=0; document.addEventListener('click',()=>window.clicked++)")

    def check(self,action='Thấy',query=QUERY):
        return app.inspect_page(self.page,{},dict(op='check',action=action,query=query),False)

    def collect_pick(self,selector,action='Lưu biến'):
        self.page.evaluate('a=>window.__qaPicker(true,a)',action)
        self.page.locator(selector).click()
        return app.pick_element(self.page,action)

    def test_capture_avoids_current_text(self):
        self.load('<a href="/item/123"><span class="word-break">PAKN20261225-000002</span></a>')
        result=self.collect_pick('.word-break')
        self.assertEqual(result['preview'],'PAKN20261225-000002')
        self.assertNotIn('PAKN',str(result['options']))
        self.page.locator('span.word-break').evaluate("n=>n.innerText='NEW-90'")
        self.assertEqual(app.target(self.page,result['options'][0]).inner_text(),'NEW-90')
        self.load('<input id="secret" type="password" value="private">')
        with self.assertRaisesRegex(ValueError,'mật khẩu'):
            self.collect_pick('#secret')

    def test_capture_row_follows_column_and_key(self):
        self.load("""<table><thead><tr><th>Customer</th><th>Code</th></tr></thead>
            <tbody><tr><td>Alex</td><td><a>INV-123</a></td></tr>
            <tr><td>Sam</td><td><a>INV-456</a></td></tr></tbody></table>""")
        result=self.collect_pick('text=INV-456')
        self.assertFalse(result['options'])
        self.assertEqual(result['preview'],'INV-456')
        query=result['row'].replace('__QA_ROW_KEY__','"{{key}}"')
        app.validate([['Lưu biến',query,'invoice']])
        def read():
            return app.action_target(self.page,query,'Lưu biến',dict(key='Sam'))
        self.assertEqual(read().inner_text(),'INV-456')
        self.page.evaluate("""()=>{
            for(const row of document.querySelectorAll("tr"))row.prepend(row.lastElementChild)
            const body=document.querySelector("tbody")
            body.prepend(body.lastElementChild)
            body.querySelector('a').innerText='ORD-789'
        }""")
        self.assertEqual(read().inner_text(),'ORD-789')
        self.page.evaluate("document.querySelector('tbody').lastElementChild.lastElementChild.innerText='Sam'")
        with self.assertRaisesRegex(ValueError,'nhiều phần tử'):
            app.steps_api.collect(self.page,read(),'Lưu biến',query,1,app.stop,'https://local.example')

    def test_capture_grid_and_feedback(self):
        self.load("""<div role=grid>
          <div role=row id=alpha><div role=gridcell>Alice</div><div role=gridcell><a><span class=word-break>ABC-555</span></a></div></div>
          <div role=row id=beta><div role=gridcell>Bob</div><div role=gridcell><a><span class=word-break>ABC-666</span></a></div></div>
          </div><div role=status>Đã tạo DH-77</div>""")
        picked=self.collect_pick('#beta span')
        self.assertFalse(picked['options'])
        query=picked['row'].replace('__QA_ROW_KEY__','"Bob"')
        self.assertEqual(app.target(self.page,query).inner_text(),'ABC-666')
        feedback=self.collect_pick('[role=status]','Lấy mã thông báo')
        self.assertEqual(feedback['preview'],'DH-77')
        self.assertNotIn('DH-77',feedback['options'][0])

    def test_hidden_copy(self):
        self.load('<section hidden>'+BUTTON+'</section>'+BUTTON)
        for query in (QUERY,"xpath=//button",'css=button'):
            self.assertEqual(self.check(query=query),dict(count=2,visible=True,visibleCount=1))
            self.assertEqual(app.action_target(self.page,query,'Bấm').count(),1)
        self.assertFalse(self.check('Chờ biến mất')['visible'])
        app.action_target(self.page,QUERY,'Bấm').click()
        self.assertEqual(self.page.evaluate('clicked'),1)

    def test_numbered_selection_and_reorder(self):
        self.load('<section><h2>Hồ sơ</h2>'+BUTTON+'</section><section><h2>Phản ánh</h2>'+BUTTON+'</section>')
        page=self.page
        pick=app.pick_element
        def choose(page,action):
            self.assertEqual(page.locator('body ~ div span').count(),2)
            page.locator('h2').first.click()
            self.assertFalse(page.evaluate('!!window.__qaSelected'))
            page.locator('rect').last.click()
            self.assertTrue(page.evaluate('!!window.__qaSelected'))
            return pick(page,action)
        with patch.object(app,'pick_element',side_effect=choose):
            result=self.check('Bấm')
        self.assertEqual(result['matched'],2)
        self.assertFalse(result['requiresConfirmation'],result)
        self.assertEqual(page.evaluate('clicked'),0)
        page.evaluate("document.querySelector('section').parentElement.append(document.querySelector('section'))")
        for q in result['options']:
            node=app.action_target(page,q,'Bấm')
            self.assertEqual(node.count(),1,q)
            self.assertEqual(node.evaluate("n=>n.closest('section').querySelector('h2').innerText"),'Phản ánh',q)
        self.assertEqual(page.locator('body ~ div span').count(),0)
        app.action_target(page,result['options'][0],'Bấm').click()
        self.assertEqual(page.evaluate('clicked'),1)

    def test_no_silent_first_match(self):
        self.load(BUTTON+BUTTON)
        with self.assertRaises(Error):
            app.action_target(self.page,QUERY,'Bấm').click()
        self.assertEqual(self.page.evaluate('clicked'),0)
        self.page.evaluate('window.__qaPicker(true)')
        self.page.locator('rect').last.click()
        result=app.pick_element(self.page)
        self.assertTrue(result['requiresConfirmation'],result)
        self.assertTrue(app.positional_locator(result['options'][0]))

    def test_generated_id_and_dynamic_caption(self):
        self.load('<button id="mat-button-81" data-testid="inbox"><span>Inbox (5)</span></button>'
                  '<a href="/details/123?token=do-not-log">INV-000421</a>')
        self.page.evaluate("window.__qaPicker(true,'Bấm')")
        self.page.locator('button span').click()
        result=app.pick_element(self.page,'Bấm')
        self.assertEqual(result['risks'],['id','value'])
        self.assertEqual(result['options'][0],'css=[data-testid=inbox]')
        self.assertFalse(any('mat-button-81' in q for q in result['options']))
        self.assertEqual(self.check('Bấm',result['options'][0])['risks'],['id','value'])
        self.page.evaluate("window.__qaPicker(true,'Bấm')")
        self.page.locator('a').click()
        picked=app.pick_element(self.page,'Bấm')
        self.assertEqual(picked['risks'],['route','code'])
        self.assertNotIn('do-not-log',str(picked))

    def test_dynamic_locators(self):
        self.load('<div role="gridcell"><a href="/details"></a></div><label for="n"></label><input id="n"><span>css=#n</span>')
        value="""Đơn O'Neil "A" | [2] >> #1"""
        self.page.evaluate("""v=>{
          const a=document.querySelector('a'),input=document.querySelector('input')
          a.textContent=a.dataset.code=input.placeholder=document.querySelector('label').textContent=v
          a.id=v.replaceAll(' ','_')
        }""",value)
        variables=dict(code=value,first='Đơn',last=value[4:],key=value.replace(' ','_'))
        for q in ['role=link|{{code}}','role=gridcell|{{first}} {{last}}','css=a[data-code="{{code}}"]',
                  "//a[text()='{{code}}']", 'xpath=//a[@data-code="{{first}} {{last}}"]',
                  'label={{code}}','hint={{code}}','css=#{{key}}']:
            self.assertEqual(app.target(self.page,q,variables).count(),1,q)
        self.assertEqual(app.target(self.page,'{{id}}',dict(id='css=#n')).inner_text(),'css=#n')
        data=dict(op='check',query='role=link|{{code}}',locatorVariables=variables)
        self.assertTrue(app.inspect_page(self.page,{},data,False)['visible'])
        self.page.evaluate("()=>{const a=document.querySelector('a'); a.after(a.cloneNode(true))}")
        with self.assertRaisesRegex(ValueError,'2 phần tử'): app.inspect_page(self.page,{},data,False)

    def test_label_to_input_and_escape(self):
        self.load('<label for="email">Email</label><input id="email">'+BUTTON+BUTTON)
        self.page.evaluate("window.__qaPicker(true,'Nhập')")
        self.page.locator('label').click()
        options=app.pick_element(self.page,'Nhập')['options']
        self.assertIn('css=#email',options)
        self.assertIn(options[0],('label=Email','css=#email'))
        app.action_target(self.page,options[0],'Nhập').fill('demo@example.test')
        self.assertEqual(self.page.locator('#email').input_value(),'demo@example.test')
        pick=app.pick_element
        def cancel(page,action):
            page.keyboard.press('Escape')
            return pick(page,action)
        with patch.object(app,'pick_element',side_effect=cancel):
            self.assertTrue(self.check()['cancelled'])
        self.assertEqual(self.page.locator('body ~ div span').count(),0)
