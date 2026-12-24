"""Check annotated screenshots in headless Chrome using only a local test page."""
from pathlib import Path
import tempfile
from PIL import Image
from playwright.sync_api import sync_playwright
from qa_evidence import capture


def check():
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        folder=Path(tmp)
        browser=pw.chromium.launch(channel='chrome',headless=True)
        page=browser.new_page(viewport={'width':800,'height':500},device_scale_factor=2)
        page.route('**/*',lambda route:route.abort())
        page.set_content('''<style>
            body {font:18px Arial;background:white}
            button,input,div {position:absolute;left:80px;width:180px;height:42px}
            </style><input type=password style="top:30px" value="sample">
            <button style="top:140px">Thêm mới</button>
            <button style="top:220px">Thêm mới</button>
            <div style="top:320px" role="listbox">Lĩnh vực</div>
            <div style="top:920px" id="far">Nội dung sai</div>''')
        def snap(selector,action='Bấm',query='css=button'):
            return capture(page,folder,page.locator(selector),action,query,9)
        result=snap('button')
        assert result['markKind']=='target'
        with Image.open(folder/result['shot']) as marked, Image.open(folder/result['originalShot']) as original:
            assert marked.size==original.size==(800,500)
            for y in (140,220):
                assert marked.getpixel((76,y))[:3]==(220,24,46)
                assert marked.getpixel((79,y))[:3]!= (220,24,46)
                assert original.getpixel((76,y))[:3]==(255,255,255)
            for image in (marked,original):
                assert image.getpixel((90,40))[:3]==(255,0,255)
        assert snap('mat-option','Chọn','role=option|Cây xanh')['markKind']=='dropdown'
        assert snap('#missing','Thấy','css=#missing')['markKind']=='none'
        far=snap('#far','Bằng','css=#far')
        with Image.open(folder/far['shot']) as photo:
            assert photo.getpixel((76,930))[:3]==(220,24,46)
        browser.close()
        print('Screenshot checks OK')


if __name__=='__main__':
    check()
