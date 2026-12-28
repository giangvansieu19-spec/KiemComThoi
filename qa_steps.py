"""Conditions and inputs shared by single cases and sequential flows."""
import base64
import mimetypes
import re
import time
import uuid
from urllib.parse import unquote, urlsplit

from playwright.sync_api import TimeoutError as BrowserTimeout


CHECKS = {'Thấy', 'Chờ hiển thị', 'Chờ biến mất', 'Chờ chuyển trang', 'Bằng',
          'Chứa', 'Không rỗng', 'Được bật', 'Bị vô hiệu hóa', 'Đã tích chọn', 'Số lượng'}
MESSAGE_ACTIONS = ('Lấy mã thông báo', 'Lấy mã số')
CAPTURES = ('Lưu biến', *MESSAGE_ACTIONS, 'Lấy ID từ URL')
SAVE_SCOPE = 'Dữ liệu kiểm thử'


def saves_capture(step):
    return len(step) == 5 and step[0] in CAPTURES and step[4] == SAVE_SCOPE


READS = {'Bằng', 'Chứa', 'Không rỗng', 'Được bật', 'Bị vô hiệu hóa',
         'Đã tích chọn', 'Số lượng'}
VARIABLE = re.compile(r'{{([a-zA-Z_]\w*)}}')
VARIABLE_INPUTS = {'Nhập', 'Chọn', 'Bằng', 'Chứa', 'Số lượng', 'Dữ liệu', 'Phím'}
STATES = {'Được bật': 'Bật', 'Bị vô hiệu hóa': 'Khóa', 'Đã tích chọn': 'Đã tích'}


def validate_notes(notes, count):
    if not isinstance(notes, list) or len(notes) > 200:
        raise ValueError('Mỗi kịch bản có tối đa 200 ghi chú.')
    for note in notes:
        if (not isinstance(note, dict) or set(note) != {'at', 'text'}
                or type(note['at']) is not int or not 0 <= note['at'] <= count):
            raise ValueError('Vị trí ghi chú không hợp lệ.')
        text = note['text']
        if (not isinstance(text, str) or not text.strip() or len(text) > 1000
                or re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', text)):
            raise ValueError('Ghi chú cần có nội dung và tối đa 1.000 ký tự.')
    return sorted(notes, key=lambda note: note['at'])


class Mismatch(ValueError):
    pass


def validate_value(action, value):
    if action in CAPTURES and (not re.fullmatch(r'[a-zA-Z_]\w*', value)
                               or value.lower() in ('user', 'pass')):
        raise ValueError('Tên biến bắt đầu bằng chữ hoặc _, không chứa dấu cách và khác user, pass.')
    if action in ('Chứa', 'Tải tệp lên') and not value.strip():
        raise ValueError('Thiếu giá trị cho bước ' + action)
    if action == 'Số lượng' and not (re.fullmatch(r'[0-9]+', value) or VARIABLE.fullmatch(value)):
        raise ValueError('Số lượng phải là số nguyên không âm hoặc biến.')


def accepts_variables(action, value):
    return action in VARIABLE_INPUTS and not (action == 'Nhập' and value in ('{{user}}', '{{pass}}'))


NON_LOCATORS = {'Mở','Dữ liệu','Chờ tải trang','Chờ chuyển trang','Chờ cố định','Lấy ID từ URL'}
XPATH_PREFIXES = ('xpath=', '//', '(//', '/html/')
CSS_STRINGS = re.compile(r'''"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*' ''', re.X)
XPATH_STRINGS = re.compile(r'''"[^"]*"|'[^']*' ''', re.X)


def locator_names(action, query):
    return set() if action in NON_LOCATORS else set(VARIABLE.findall(query))


def xpath_literal(text):
    if "'" not in text:
        return "'" + text + "'"
    if '"' not in text:
        return '"' + text + '"'
    return 'concat(' + ''', "'", '''.join("'"+part+"'" for part in text.split("'")) + ')'


def locator_value(query, variables):
    """Substitute data only, never parse a substituted value as a new selector."""
    if '{{' not in query and '}}' not in query:
        return query
    rest = VARIABLE.sub('', query)
    if '{{' in rest or '}}' in rest:
        raise ValueError('Sai cú pháp biến trong Đối tượng. Dùng {{ten_bien}}.')
    for name in VARIABLE.findall(query):
        if name.lower() in ('user','pass'):
            raise ValueError('Không dùng biến tài khoản trong Đối tượng.')
        if name not in variables:
            raise ValueError('Chưa có biến '+name+'. Kiểm tra môi trường hoặc chạy luồng từ bước Thu thập dữ liệu.')
        if not variables[name].strip() or '\x00' in variables[name]:
            raise ValueError('Biến '+name+' trong Đối tượng trống hoặc không hợp lệ.')
    if query.startswith('role='):
        role, sep, name = query.partition('|')
        if not sep or '{{' in role:
            raise ValueError('Đặt biến sau dấu |, ví dụ role=link|{{ma}}.')
        return role+sep+resolve(name,variables)
    css = query.startswith('css=')
    if not css and not query.startswith(XPATH_PREFIXES):
        return resolve(query, variables)
    def css_value(match):
        # Hex escapes also keep quotes, brackets and >> inside the CSS value.
        return ''.join('\\'+format(ord(c),'x')+' ' for c in variables[match[1]])
    if css and re.fullmatch(r'css=#\{\{[a-zA-Z_]\w*\}\}',query):
        return VARIABLE.sub(css_value,query)
    literals = CSS_STRINGS if css else XPATH_STRINGS
    if VARIABLE.search(literals.sub('', query)):
        raise ValueError('Trong CSS hoặc XPath, đặt biến trong dấu nháy, ví dụ [data-id="{{ma}}"].')
    def replace(match):
        literal = match[0]
        if not VARIABLE.search(literal):
            return literal
        if css:
            if '\\' in literal:
                raise ValueError('Không kết hợp ký tự thoát CSS và biến trong cùng giá trị.')
            return VARIABLE.sub(css_value,literal)
        return xpath_literal(resolve(literal[1:-1],variables))
    return literals.sub(replace,query)


def validate_locator(action, query):
    if action == 'Lấy ID từ URL' and not re.fullmatch(r'/(?:[^/?#*{}\\\s]+/)*',query):
        raise ValueError('Nhập phần đường dẫn trước ID, bắt đầu và kết thúc bằng /, ví dụ /orders/.')
    if action not in NON_LOCATORS and ('{{' in query or '}}' in query):
        locator_value(query,dict.fromkeys(VARIABLE.findall(query),'sample'))


def check_inputs(case, defined, files):
    for index, (action, query, value, *rest) in enumerate(case['steps'], 1):
        validate_locator(action,query)
        for name in locator_names(action,query):
            if name not in defined:
                raise ValueError(f"{case['name']} · Bước {index} cần biến {name} trong Đối tượng. "
                                 "Khai báo trong Dữ liệu kiểm thử hoặc chạy bước Thu thập dữ liệu trước đó.")
        if action in CAPTURES:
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
                                     "Khai báo trong Dữ liệu kiểm thử hoặc chạy bước Thu thập dữ liệu trước đó.")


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
  return e.matches('input,textarea,select,option,output,progress,meter') ? String(e.value) : (e.innerText ?? e.textContent).trim()
}"""


def message_code(text, numeric=False):
    # Ignore quantities, percentages, dates and times. Numeric IDs require opt-in.
    codes = []
    for match in re.finditer(r'\w+(?:[-.]\w+)*', text):
        token = match.group()
        if not re.search('[0-9]',token):
            continue
        before, after = text[:match.start()], text[match.end():]
        if re.match(r'\s*[%‰₫$€£]|\s*(?:VND|VNĐ|USD|EUR)\b',after,re.I):
            continue
        if numeric:
            if not token.isascii() or not token.isdigit():
                continue
            if re.search(r'\d[,:/]$|[$€£₫]\s*$',before) or re.match(r'[,:/]\d',after):
                continue
            if text.strip()!=token and not re.search(r'(?:\b(?:mã|id|code|no)\b(?:\s+[^\W\d_]+){0,4}\s*[:=.#-]?|#)\s*$',before,re.I):
                continue
        elif not re.search('[A-Za-z]',token):
            continue
        codes.append(token)
    if len(codes) > 1:
        raise ValueError('Thông báo có nhiều giá trị chứa số. Hãy chọn riêng phần tử chứa mã.')
    return codes[0] if codes else ''


def capture_value(raw, action):
    if raw is None:
        raise ValueError('Không đọc giá trị trường mật khẩu.')
    return message_code(raw,action=='Lấy mã số') if action in MESSAGE_ACTIONS else raw


def collect(page, loc, action, query, timeout, stop, env_url):
    """Preview and execution share extraction rules. Never put raw data in errors."""
    deadline = time.monotonic() + timeout
    validate_locator(action, query)
    reason = 'Không tìm thấy phần tử đang hiển thị.'
    while not stop.is_set():
        if action == 'Lấy ID từ URL':
            current = page.url
            url = urlsplit(current)
            path = url.path.removesuffix('/')
            if url.scheme in ('https','http') and origin(current) == origin(env_url) and path.startswith(query):
                value = unquote(path[len(query):])
                if value.strip() and not re.search(r'[/\\\x00-\x1f]',value):
                    return value
            reason = 'URL chưa khớp đường dẫn và một ID cuối trang. Kiểm tra phần trước ID.'
        else:
            try:
                raw = loc.evaluate(READ_VALUE, timeout=max(1, int((deadline-time.monotonic())*1000)))
            except BrowserTimeout:
                break
            except Exception as exc:
                if 'strict mode violation' in str(exc):
                    raise ValueError('Có nhiều phần tử hiển thị. Hãy chọn đúng một phần tử để lấy dữ liệu.') from None
                raise
            raw = capture_value(raw, action)
            if action in MESSAGE_ACTIONS:
                reason = ('Chọn riêng ô chứa số hoặc thông báo có dạng “Mã: 00123”.' if action=='Lấy mã số'
                          else 'Chưa tìm thấy mã gồm chữ và số. Nếu mã chỉ gồm số, chọn nguồn Mã số.')
            else:
                reason = 'Phần tử đang trống. Kiểm tra lại dữ liệu hoặc thời gian chờ.'
            if raw.strip():
                return raw
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        # Pump browser events while waiting for SPA navigation.
        page.wait_for_timeout(min(120, max(1, int(remaining*1000))))
    if stop.is_set():
        raise RuntimeError('Đã dừng kiểm tra.')
    raise ValueError(reason)


def origin(url):
    u = urlsplit(url)
    if u.scheme not in ('http','https') or not u.hostname or u.username:
        raise ValueError('URL không hợp lệ')
    return u.scheme, u.hostname, u.port if u.port is not None else (443 if u.scheme=='https' else 80)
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
    actual = None
    def evaluate(*args):
        try:
            return loc.evaluate(*args, timeout=max(1, int((deadline - time.monotonic()) * 1000)))
        except BrowserTimeout as error:
            # A final poll may time out after an earlier successful read.
            if actual is not None:
                raise Mismatch(actual) from error
            raise
    while True:
        if action == 'Số lượng':
            actual = str(loc.count())
            ok = int(actual) == int(value)
        elif action in STATES:
            actual = evaluate(READ_STATE, action == 'Đã tích chọn')
            if actual is None:
                raise ValueError('Đối tượng không hỗ trợ kiểm tra trạng thái này.')
            ok = actual == STATES[action]
        else:
            actual = evaluate(READ_VALUE)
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
