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
        self.page.add_script_tag(path=app.WEB/'picker.js')
        self.page.evaluate("window.clicked=0; document.addEventListener('click',()=>window.clicked++)")

    def check(self,action='Thấy',query=QUERY):
        return app.inspect_page(self.page,{},dict(op='check',action=action,query=query),False)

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
