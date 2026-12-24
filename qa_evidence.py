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
        for selector in ('[role=listbox]', 'mat-select[aria-expanded=true]'):
            panels = regions(page.locator(selector))
            if len(panels) == 1:
                return panels, 'dropdown'
            if panels:
                break
    # Only use an explicit, uniquely identifiable CSS ancestor.
    if locator is not None and query.startswith('css='):
        match = re.fullmatch(r'css=([#.]?[\w-]+)(?:\s+>\s+|\s+)[\w.#-]+(?:\[[\w-]+=[\w-]+\])?', query)
        if match and match[1] not in ('html', 'body', 'div', 'form', 'app-root'):
            parents = regions(page.locator(match[1]))
            if len(parents) == 1:
                return parents, 'parent'
    return [], ''


def label_font():
    fonts = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts'
    for name in (fonts / 'segoeuib.ttf', 'DejaVuSans-Bold.ttf'):
        try:
            return ImageFont.truetype(str(name), 15)
        except OSError:
            continue
    return ImageFont.load_default(size=15)


def annotate(png, boxes, step, kind):
    with Image.open(io.BytesIO(png)) as image:
        image = image.convert('RGB')
    width, height = image.size
    draw = ImageDraw.Draw(image)
    font = label_font()
    labels = []
    for index, (x, y, right, bottom) in enumerate(boxes, 1):
        if right <= 0 or bottom <= 0 or x >= width or y >= height:
            continue
        rect = (max(0, round(x)-4), max(0, round(y)-4),
                min(width-1, round(right)+4), min(height-1, round(bottom)+4))
        draw.rectangle(rect, outline=RED, width=3)
        text = f'Bước {step}'
        if kind == 'parent':
            text += ' · Vùng chứa'
        elif kind == 'dropdown':
            text += ' · Danh sách'
        elif len(boxes) > 1:
            text += f' · #{index}'
        labels.append((text, rect))
    if not labels:
        return None
    occupied = [r for _, r in labels]
    for text, (x, y, right, bottom) in labels:
        w, h = round(draw.textlength(text, font=font))+16, 25
        places = [(x, y-h), (x, bottom+1), (right+1, y), (x-w, y)]
        for left, top in places:
            left = max(0, min(left, width-w))
            if top < 0 or top+h > height:
                continue
            if any(left < r and left+w > l and top < b and top+h > t for l,t,r,b in occupied):
                continue
            badge = (left, top, left+w-1, top+h-1)
            draw.rounded_rectangle(badge, radius=4, fill=RED)
            draw.text((left+8, top+h//2), text, font=font, fill='white', anchor='lm')
            occupied.append(badge)
            break
    output = io.BytesIO()
    image.save(output, format='PNG')
    return output.getvalue()


def save_png(folder, png):
    path = folder / (uuid.uuid4().hex+'.png')
    try:
        path.write_bytes(png)
    except OSError:
        path.unlink(missing_ok=True)
        raise
    return path.name


def capture(page, folder, locator, action, query, step):
    try:
        boxes, kind = locate_failure(page, locator, action, query)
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
        png = page.screenshot(mask=mask, scale='css', timeout=4000, full_page=full_page)
        original = save_png(folder, png)
    except Exception:
        logging.warning('Không thể chụp ảnh lỗi ở bước %s', step)
        return {}
    if boxes:
        try:
            marked = annotate(png, boxes, step, kind)
            if marked:
                return dict(shot=save_png(folder, marked), originalShot=original, markKind=kind)
        except Exception:
            logging.warning('Không thể đánh dấu ảnh lỗi ở bước %s', step)
    return dict(shot=original, markKind='none')
