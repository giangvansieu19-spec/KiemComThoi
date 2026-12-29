"""Capture masked failure evidence and draw annotations without changing the page."""
import io
import logging
import os
import re
import uuid
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


SHOT_FIELDS = ('shot', 'originalShot')
RED = '#dc182e'
ORANGE = '#c45108'
RELATED = {'dropdown':'Danh sách', 'parent':'Vùng chứa', 'table':'Bảng kết quả',
           'previous':'Vừa bấm', 'control':'Nút đã thấy'}


class PreviousControl:
    """Keep the actual node for one step only. Never reselect a replacement."""
    def __init__(self):
        self.node = None

    def clear(self):
        if self.node is not None:
            try:
                self.node.dispose()
            except Exception:
                pass  # Navigation may already have destroyed the context.
            self.node = None

    def remember(self, page, locator, action, step):
        self.clear()
        try:
            self.url = page.url
            self.step = step
            self.kind = 'previous' if action == 'Bấm' else 'control'
            nodes = locator.element_handles()
            if len(nodes) == 1:
                self.node = nodes[0]
            else:
                for node in nodes:
                    node.dispose()
        except Exception:
            self.clear()

    def region(self, page, step):
        if self.node is None or step != self.step + 1 or page.url != self.url:
            return [], ''
        box = self.node.evaluate("""(node, clicked) => {
            if (!node.isConnected || (!clicked && !node.matches(
                'button,[role=button],input[type=submit],a[href]'))) return null
            const r = node.getBoundingClientRect()
            if (!r.width || !r.height || getComputedStyle(node).visibility !== 'visible') return null
            const hit = document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)
            return node.contains(hit) ? [r.left,r.top,r.right,r.bottom] : null
        }""", self.kind == 'previous')
        return ([box], self.kind) if box else ([], '')


def shot_files(records):
    return {row[key] for row in records for key in SHOT_FIELDS if row.get(key)}


def regions(locator):
    if locator is None:
        return []
    return locator.evaluate_all("""nodes => nodes.flatMap(node => {
        const r = node.getBoundingClientRect()
        if (!r.width || !r.height || getComputedStyle(node).visibility !== 'visible') return []
        return [[r.left, r.top, r.right, r.bottom]]
    })""")


def locate_failure(page, locator, action, query):
    boxes = regions(locator)
    if boxes:
        return boxes, 'target'
    if action == 'Chọn' and query.startswith(('role=option|', 'css=mat-option')):
        for selector in ('[role=listbox],.mat-select-panel,.mat-mdc-select-panel',
                         'mat-select[aria-expanded=true],[role=combobox][aria-expanded=true]'):
            panels = regions(page.locator(selector))
            if len(panels) == 1:
                return panels, 'dropdown'
            if panels:
                break
    # Only use an explicit, uniquely identifiable CSS ancestor.
    if locator is not None and query.startswith('css='):
        match = re.fullmatch(r'css=([\w.#-]+(?:\s+[\w.#-]+)*)(?:\s+>\s+|\s+)[\w.#-]+(?:\[[\w-]+=[\w-]+\])?', query)
        if match and match[1] not in ('html', 'body', 'div', 'form', 'app-root'):
            parents = regions(page.locator(match[1]))
            if len(parents) == 1:
                return parents, 'parent'
    if re.match(r'role=(?:gridcell|cell|row|rowheader|columnheader)\||css=(?:table|tr|td|th)\b', query):
        tables = regions(page.locator('table,mat-table,[role=grid],[role=table],[role=treegrid]'))
        if len(tables) == 1:
            return tables, 'table'
    return [], ''


def label_font():
    fonts = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts'
    for name in (fonts / 'segoeuib.ttf', 'DejaVuSans-Bold.ttf'):
        try:
            return ImageFont.truetype(str(name), 15)
        except OSError:
            continue
    return ImageFont.load_default(size=15)


def failure_note(action, query, step, timeout):
    if not step:
        return 'FAIL · Lỗi trước khi chạy bước đầu tiên'
    reason = {'Chờ chuyển trang':'URL chưa khớp', 'Chờ tải trang':'Trang chưa tải xong',
              'Chọn':'Chưa chọn được mục', 'Bấm':'Chưa bấm được phần tử',
              'Nhập':'Chưa nhập được dữ liệu'}.get(action, 'Bước kiểm thử thất bại')
    if action in ('Thấy', 'Chờ hiển thị'):
        reason = 'Chưa thấy hình ảnh' if re.search(r'(?:css=|[ >])img\b', query) else 'Chưa thấy phần tử'
    delay = f' sau {timeout} giây' if timeout else ''
    return f'FAIL · Bước {step} · {reason}{delay}'


def annotate(png, boxes, step, kind, note):
    with Image.open(io.BytesIO(png)) as image:
        image = image.convert('RGB')
    width, height = image.size
    draw = ImageDraw.Draw(image)
    font = label_font()
    labels = []
    color = ORANGE if kind in RELATED else RED
    for index, (x, y, right, bottom) in enumerate(boxes, 1):
        if right <= 0 or bottom <= 0 or x >= width or y >= height:
            continue
        rect = (max(0, round(x)-4), max(0, round(y)-4),
                min(width-1, round(right)+4), min(height-1, round(bottom)+4))
        draw.rectangle(rect, outline=color, width=3)
        text = f'Bước {step}'
        if kind in RELATED:
            text = RELATED[kind]
            if kind in ('previous', 'control'):
                text += f' · Bước {step-1}'
        elif len(boxes) > 1:
            text += f' · #{index}'
        labels.append((text, rect))
    if not labels:
        kind = 'note'
    occupied = [r for _, r in labels]
    for text, (x, y, right, bottom) in labels[:20]:
        w, h = round(draw.textlength(text, font=font))+16, 25
        places = [(x, y-h), (x, bottom+1), (right+1, y), (x-w, y)]
        for left, top in places:
            left = max(0, min(left, width-w))
            if top < 0 or top+h > height:
                continue
            if any(left < r and left+w > l and top < b and top+h > t for l,t,r,b in occupied):
                continue
            badge = (left, top, left+w-1, top+h-1)
            draw.rounded_rectangle(badge, radius=4, fill=color)
            draw.text((left+8, top+h//2), text, font=font, fill='white', anchor='lm')
            occupied.append(badge)
            break
    if kind != 'target':
        hint = ('Khung cam · ' + RELATED[kind] + ' (tham khảo)' if kind in RELATED
                else 'Không có vị trí rõ ràng để đánh dấu')
        lines = []
        for line in (note, hint):
            part = ''
            for word in line.split():
                if part and draw.textlength(part+' '+word, font=font) > width-24:
                    lines.append(part)
                    part = ''
                part = (part+' '+word).strip()
            lines.append(part)
        offset = 14+22*len(lines)
        canvas = Image.new('RGB', (width,height+offset), '#fff6ed')
        canvas.paste(image, (0,offset))
        draw = ImageDraw.Draw(canvas)
        for i,line in enumerate(lines):
            draw.text((12,18+i*22), line, font=font, fill='#813609', anchor='lm')
        image = canvas
    output = io.BytesIO()
    image.save(output, format='PNG')
    return output.getvalue(), kind


def save_png(folder, png):
    path = folder / (uuid.uuid4().hex+'.png')
    try:
        path.write_bytes(png)
    except OSError:
        path.unlink(missing_ok=True)
        raise
    return path.name


def capture(page, folder, locator, action, query, step, *, previous=None, timeout=None):
    try:
        boxes, kind = locate_failure(page, locator, action, query)
        if not boxes and previous and action in ('Chờ chuyển trang','Chờ tải trang','Thấy','Chờ hiển thị'):
            boxes, kind = previous.region(page, step)
    except Exception:
        boxes, kind = [], ''
    full_page = False
    if boxes and page.viewport_size:
        width, height = page.viewport_size['width'], page.viewport_size['height']
        if any(x < 0 or y < 0 or r > width or b > height for x,y,r,b in boxes):
            try:
                dx,dy,w,h = page.evaluate("""() => [scrollX,scrollY,
                    document.documentElement.scrollWidth,document.documentElement.scrollHeight]""")
                # Avoid allocating a huge bitmap on unbounded, virtualized pages.
                if w*h <= 16_000_000 and max(w,h) <= 16000:
                    boxes = [(x+dx,y+dy,r+dx,b+dy) for x,y,r,b in boxes]
                    full_page = True
            except Exception:
                pass
    try:
        mask = [page.locator('input[type=password]')]
        try:
            png = page.screenshot(mask=mask, scale='css', timeout=4000, full_page=full_page)
        except Exception:
            if not full_page:
                raise
            boxes = []
            png = page.screenshot(mask=mask, scale='css', timeout=4000)
        original = save_png(folder, png)
    except Exception:
        logging.warning('Không thể chụp ảnh lỗi ở bước %s', step)
        return {}
    try:
        note = failure_note(action, query, step, timeout)
        marked, kind = annotate(png, boxes, step, kind, note)
        return dict(shot=save_png(folder, marked), originalShot=original, markKind=kind)
    except Exception:
        logging.warning('Không thể đánh dấu ảnh lỗi ở bước %s', step)
    return dict(shot=original, markKind='none')
