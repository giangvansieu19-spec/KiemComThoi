"""Project/environment test inputs. Only placeholders belong to case steps."""
import io
import re
import uuid
from contextlib import closing

import openpyxl
from . import steps as qa_steps


HEADERS = ('Tên biến', 'Giá trị', 'Ghi chú')


def check_name(name):
    if not re.fullmatch(r'[a-zA-Z_]\w{0,63}', name) or name.lower() in ('user', 'pass'):
        raise ValueError('Tên biến tối đa 64 ký tự, bắt đầu bằng chữ A–Z hoặc _, không có khoảng trắng. user và pass dành cho tài khoản.')


def references(steps, *, inputs_only=False):
    names = set()
    written = set()
    for action, query, value, *_ in steps:
        names.update(qa_steps.locator_names(action,query) - written)
        if qa_steps.accepts_variables(action,value):
            names.update(set(qa_steps.VARIABLE.findall(value)) - written)
        if inputs_only and action in qa_steps.CAPTURES:
            written.add(value)
    return names


def outputs(steps):
    return {s[2] for s in steps if qa_steps.saves_capture(s)}


def captures(steps):
    return {s[2] for s in steps if s[0] in qa_steps.CAPTURES}


def usage(cases):
    result = {}
    for case in cases:
        steps = case.get('steps', [])
        for name in references(steps) | outputs(steps):
            result.setdefault((case.get('envId'), name), []).append(case['name'])
    return result


def public(record):
    fields = ('id', 'name', 'project', 'envId', 'note', 'sensitive')
    result = {key: record[key] for key in fields}
    if not record['sensitive']:
        result['value'] = record['value']
    return result


def state(records, cases):
    used = usage(cases)
    return [dict(public(r), needsValue=r['sensitive'] and not r.get('secret'),
                 usedBy=used.get((r['envId'], r['name']), [])) for r in records]


def make_record(data, old, project, env, encrypt):
    name = data['name'].strip()
    check_name(name)
    sensitive = data.get('sensitive') is True
    value = data.get('value', '')
    note = data.get('note', '').strip()
    if not isinstance(value, str) or len(value) > 32000 or len(note) > 1000:
        raise ValueError('Giá trị tối đa 32.000 ký tự, ghi chú tối đa 1.000 ký tự.')
    record = dict(id=old.get('id') or uuid.uuid4().hex, project=project, envId=env,
                  name=name, note=note, sensitive=sensitive)
    if sensitive and not value and old.get('secret'):
        record['secret'] = old['secret']
    elif not value:
        raise ValueError('Hãy nhập giá trị cho biến ' + name + '.')
    elif sensitive:
        record['secret'] = encrypt(value)
    else:
        record['value'] = value
    return record


def check_writers(steps, names):
    saved = outputs(steps)
    for step in steps:
        action, query, value = step[:3]
        for key in qa_steps.locator_names(action,query):
            if key in names and names[key].get('sensitive'):
                raise ValueError('Không dùng biến nhạy cảm '+key+' trong Đối tượng.')
        if qa_steps.saves_capture(step):
            check_name(value)
            if names.get(value, {}).get('sensitive'):
                raise ValueError('Không thể cập nhật biến nhạy cảm '+value+' từ bước thu thập.')
        elif action in qa_steps.CAPTURES and (value in names or value in saved):
            raise ValueError('Biến động trùng tên biến tĩnh ' + value + '. Hãy đổi tên biến động.')


def export_excel(records):
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = 'Biến kiểm thử'
    sheet.append(HEADERS)
    for r in sorted(records, key=lambda x: x['name']):
        if r['sensitive']:
            continue
        sheet.append([r['name'], r['value'], r['note']])
        for cell in sheet[sheet.max_row]:
            cell.data_type = 's'
            cell.number_format = '@'
    for col in 'ABC':
        sheet.column_dimensions[col].width = 36
    sheet.freeze_panes = 'A2'
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def import_excel(content):
    with closing(openpyxl.load_workbook(io.BytesIO(content), read_only=True)) as book:
        rows = book.worksheets[0].iter_rows(max_col=3)
        header = next(rows, ())
        if tuple(c.value for c in header[:2]) != HEADERS[:2]:
            raise ValueError('Hai cột đầu phải là Tên biến và Giá trị. Hãy dùng tệp mẫu.')
        for number, row in enumerate(rows, 2):
            if all(c.value is None for c in row):
                continue
            if any(c.data_type in ('f','e') for c in row):
                raise ValueError(f'Dòng {number} có công thức hoặc lỗi. Hãy dán giá trị dạng văn bản.')
            name, value, note = ('' if c.value is None else str(c.value) for c in row)
            yield dict(name=name.strip(), value=value, note=note)


class Runtime(dict):
    """One browser context. Only declared captures may cross into another."""
    protected = False

    def __init__(self):
        super().__init__()
        self.failed_outputs = set()
        self.imported = set()
        self.private_names = set()
        self.local_only = set()
        self.offers = set()

    def receive(self, shared, names, protected):
        self.imported = set(names)
        self.protected = bool(self.imported & protected)
        self.update((name, shared[name]) for name in names)

    def transferable(self, names, account):
        # Only captured outputs are candidates. Never copy the full session.
        hidden = [self[k] for k in self.private_names if self.get(k)]
        if account.get('user'):
            hidden.append(account['user'])
        def contains_secret(value):
            compact = re.sub(r'[\s().+-]', '', value.casefold())
            for secret in hidden:
                token = re.sub(r'[\s().+-]', '', secret.casefold())
                if secret.casefold() in value.casefold() or (len(token)>=4 and token in compact):
                    return True
            return False
        return {k:self[k] for k in names if k in self and k not in self.local_only
                and k not in self.private_names and not contains_secret(self[k])}

    def load(self, records, names, decrypt):
        if names & self.failed_outputs:
            raise ValueError('Chưa thu thập thành công biến '+sorted(names & self.failed_outputs)[0]+
                             ' trong luồng này. Đã bỏ qua giá trị cũ.')
        private = set()
        for r in records:
            key = r['name']
            if key not in names or key in self.imported:
                continue
            if r['sensitive']:
                self.protected = True
                private.add(key)
                self.private_names.add(key)
                try:
                    self[key] = decrypt(r['secret'], True)
                except (KeyError, OSError, ValueError) as error:
                    raise ValueError('Hãy nhập lại giá trị nhạy cảm cho biến ' + key) from error
            else:
                self[key] = r['value']
        return private
