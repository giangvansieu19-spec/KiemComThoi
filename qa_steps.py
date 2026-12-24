"""Conditions and inputs shared by single cases and sequential flows."""
import base64
import mimetypes
import re
import time
import uuid

from playwright.sync_api import TimeoutError as BrowserTimeout


CHECKS = {'Thấy', 'Chờ hiển thị', 'Chờ biến mất', 'Chờ chuyển trang', 'Bằng',
          'Chứa', 'Không rỗng', 'Được bật', 'Bị vô hiệu hóa', 'Đã tích chọn', 'Số lượng'}
READS = {'Bằng', 'Chứa', 'Không rỗng', 'Lưu biến', 'Được bật', 'Bị vô hiệu hóa',
         'Đã tích chọn', 'Số lượng'}
VARIABLE = re.compile(r'{{([a-zA-Z_]\w*)}}')
VARIABLE_INPUTS = {'Nhập', 'Chọn', 'Bằng', 'Chứa', 'Số lượng', 'Dữ liệu', 'Phím'}
STATES = {'Được bật': 'Bật', 'Bị vô hiệu hóa': 'Khóa', 'Đã tích chọn': 'Đã tích'}


class Mismatch(ValueError):
    pass


def validate_value(action, value):
    if action == 'Lưu biến' and (not re.fullmatch(r'[a-zA-Z_]\w*', value)
                               or value.lower() in ('user', 'pass')):
        raise ValueError('Tên biến bắt đầu bằng chữ hoặc _, không chứa dấu cách và khác user, pass.')
    if action in ('Chứa', 'Tải tệp lên') and not value.strip():
        raise ValueError('Thiếu giá trị cho bước ' + action)
    if action == 'Số lượng' and not (re.fullmatch(r'[0-9]+', value) or VARIABLE.fullmatch(value)):
        raise ValueError('Số lượng phải là số nguyên không âm hoặc biến.')


def accepts_variables(action, value):
    return action in VARIABLE_INPUTS and not (action == 'Nhập' and value in ('{{user}}', '{{pass}}'))


def check_inputs(case, defined, files):
    for index, (action, _, value, *rest) in enumerate(case['steps'], 1):
        if action == 'Lưu biến':
            defined.add(value)
        elif action == 'Tải tệp lên' and str(index-1) not in case.get('fixedFiles',{}) and value not in files:
            raise ValueError('Chưa chọn tệp ' + value)
        elif accepts_variables(action, value):
            rest = VARIABLE.sub('', value)
            if '{{' in rest or '}}' in rest:
                raise ValueError(f"{case['name']} · Bước {index} sai cú pháp biến. Dùng {{{{ma_phan_anh}}}}.")
            for name in VARIABLE.findall(value):
                if name not in defined:
                    raise ValueError(f"{case['name']} · Bước {index} cần biến {name}. "
                                     "Khai báo trong Dữ liệu kiểm thử hoặc chạy bước Lưu biến trước đó.")


def resolve(value, variables):
    def lookup(match):
        name = match[1]
        if name not in variables:
            raise ValueError('Chưa lưu biến ' + name + ' trong lượt chạy này.')
        return variables[name]
    return VARIABLE.sub(lookup, value)


FILE_LIMIT = 20_000_000
STORED_NAME = re.compile(r'[0-9a-f]{32}\.qafile')


def check_filename(name):
    if not re.fullmatch(r'[^/\\:\x00-\x1f]+', name) or name in ('.', '..'):
        raise ValueError('Tên tệp không hợp lệ.')


def file_payload(name, content):
    check_filename(name)
    return dict(name=name, buffer=content,
                mimeType=mimetypes.guess_type(name)[0] or 'application/octet-stream')


def fixed_refs(case):
    refs = case.get('fixedFiles', {})
    for index, ref in refs.items():
        if not STORED_NAME.fullmatch(ref) or not re.fullmatch(r'0|[1-9][0-9]{0,2}', index):
            raise ValueError('Tham chiếu tệp cố định không hợp lệ.')
        steps = case['steps']
        if int(index) >= len(steps) or steps[int(index)][0] != 'Tải tệp lên':
            raise ValueError('Tệp cố định không khớp bước tải tệp.')
        check_filename(steps[int(index)][2])
    return set(refs.values())


def fixed_path(folder, ref):
    if not STORED_NAME.fullmatch(ref):
        raise ValueError('Tham chiếu tệp không hợp lệ.')
    path = folder / ref
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= FILE_LIMIT:
        raise ValueError('Thiếu tệp cố định hoặc tệp không hợp lệ. Mở kịch bản và chọn lại tệp.')
    return path


def save_case_files(folder, case, old, uploads, persist):
    previous = fixed_refs(old)
    allowed = previous if case['envId'] == old.get('envId') else set()
    refs, pending = {}, {}
    for index, item in uploads.items():
        if 'ref' in item:
            ref = item['ref']
            if ref not in allowed:
                raise ValueError('Tệp không thuộc kịch bản và môi trường này. Hãy chọn lại tệp.')
        else:
            ref = uuid.uuid4().hex + '.qafile'
            pending[ref] = base64.b64decode(item['content'], validate=True)
        refs[index] = ref
    if refs:
        case['fixedFiles'] = refs
        case['fileRevision'] = (old.get('fileRevision') if refs == old.get('fixedFiles') else None) or uuid.uuid4().hex
    current = fixed_refs(case)
    total = 0
    for ref in current:
        size = len(pending[ref]) if ref in pending else fixed_path(folder, ref).stat().st_size
        total += size
        if not size or total > FILE_LIMIT:
            raise ValueError('Chọn tệp có nội dung. Tổng tệp cố định mỗi kịch bản tối đa 20 MB.')
    created = []
    try:
        for ref, content in pending.items():
            path = folder / ref
            with path.open('xb') as f:
                created.append(path)
                f.write(content)
        persist('cases', case)
    except Exception:
        for path in created:
            path.unlink(missing_ok=True)
        raise
    for ref in previous - current:
        (folder / ref).unlink(missing_ok=True)


def attachments(files):
    result = {}
    total = 0
    for item in files:
        name = item['name']
        content = base64.b64decode(item['content'], validate=True)
        total += len(content)
        if not content or total > FILE_LIMIT:
            raise ValueError('Chọn tệp có nội dung, tổng tối đa 20 MB.')
        result[item['key']] = file_payload(name, content)
    return result


READ_VALUE = """e => {
  if (e.type === 'password') return null
  return 'value' in e ? String(e.value) : (e.innerText ?? e.textContent).trim()
}"""
READ_STATE = """(e, checked) => {
  if (checked) {
    if (e.matches('input[type=checkbox],input[type=radio]'))
      return e.checked && !e.indeterminate ? 'Đã tích' : 'Chưa tích'
    if (!e.hasAttribute('aria-checked')) return null
    return e.getAttribute('aria-checked') === 'true' ? 'Đã tích' : 'Chưa tích'
  }
  if (!e.matches('input,button,textarea,select,option,fieldset,[role],[aria-disabled],mat-select')) return null
  return e.matches(':disabled') || e.closest('[aria-disabled=true]') ? 'Khóa' : 'Bật'
}"""


def read_until(loc, action, value, timeout, stop):
    """Read only. Never retry a click, submission or upload."""
    deadline = time.monotonic() + timeout
    if action == 'Số lượng' and not re.fullmatch('[0-9]+', value):
        raise ValueError('Số lượng phải là số nguyên không âm.')
    while True:
        left = max(1, int((deadline - time.monotonic()) * 1000))
        if action == 'Số lượng':
            actual = str(loc.count())
            ok = int(actual) == int(value)
        elif action in STATES:
            actual = loc.evaluate(READ_STATE, action == 'Đã tích chọn', timeout=left)
            if actual is None:
                raise ValueError('Đối tượng không hỗ trợ kiểm tra trạng thái này.')
            ok = actual == STATES[action]
        else:
            actual = loc.evaluate(READ_VALUE, timeout=left)
            if actual is None:
                raise ValueError('Không đọc giá trị trường mật khẩu')
            if action == 'Bằng':
                ok = actual == value
            elif action == 'Chứa':
                ok = bool(value.strip()) and value in actual
            else:
                ok = bool(actual.strip())
        if ok:
            return actual
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise Mismatch(actual)
        if stop.wait(min(0.15, remaining)):
            raise RuntimeError('Đã dừng kiểm tra.')
        if time.monotonic() >= deadline:
            raise Mismatch(actual)


def failure_group(action, error):
    if isinstance(error, Mismatch) or (action in CHECKS and isinstance(error, BrowserTimeout)):
        return 'Sai kết quả'
    if isinstance(error, ValueError) and not str(error).startswith('Chọn mục'):
        return 'Lỗi cấu hình'
    return 'Lỗi thao tác'
