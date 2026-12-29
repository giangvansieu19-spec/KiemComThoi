import base64, ctypes as c, io, json, os, sqlite3, threading, time, uuid, webbrowser, sys
from launcher import updates
from launcher.launcher import HOST, URL, INSTANCE, BrowserTabs
from pathlib import Path
import re, zipfile, queue
from urllib.parse import urljoin, urlsplit, parse_qs, quote
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from contextlib import closing
import openpyxl, requests
from core import __version__, environments, backup as qa_backup, projects as qa_projects, steps as steps_api
from core import telegram as qa_telegram, variables as qa_variables, wait as qa_wait
from core.backup import PROJECT_KINDS, DOCUMENT_FILE
from core.evidence import PreviousControl, capture, shot_files
from core.reports import workbook, result_label
from core.steps import origin
from playwright.sync_api import Locator, sync_playwright

ROOT=Path(__file__).resolve().parent
WEB=ROOT/'web'
DATA=ROOT/'data'
DATA.mkdir(exist_ok=True)
lock=threading.RLock()
job={'busy':False,'steps':[],'message':''}
stop=threading.Event()
def uid(): return uuid.uuid4().hex
def dump(x): return json.dumps(x,ensure_ascii=False)
def db(): return sqlite3.connect(DATA/'qa.db',timeout=10)
with closing(db()) as con:
    con.execute('CREATE TABLE IF NOT EXISTS items(id TEXT PRIMARY KEY,k TEXT,v TEXT)')
def rows(k):
    with closing(db()) as con:
        return [json.loads(r[0]) for r in con.execute('SELECT v FROM items WHERE k=? ORDER BY rowid DESC',(k,))]
def get(k,i):
    with closing(db()) as con:
        row=con.execute("SELECT v FROM items WHERE k=? AND id=?",(k,i)).fetchone()
    return json.loads(row[0]) if row else {}

DEFAULT='default'
def projects(include_archived=False):
    items=rows('projects')
    if not get('settings','defaultRemoved') and not any(p['id']==DEFAULT for p in items):
        items.append(dict(id=DEFAULT,name='Dự án mặc định'))
    return [p for p in items if include_archived or not p.get('archived')]

def project_id(value):
    if not any(p['id']==value for p in projects()):
        raise ValueError('Dự án không tồn tại')
    return value

def owner(obj):
    return obj.get('project',DEFAULT)

def scoped(kind,key,pid):
    record=get(kind,key)
    if not record or owner(record)!=pid:
        raise ValueError('Dữ liệu không thuộc dự án đã chọn hoặc đã bị xóa.')
    return record

def move_case(key,pid,destination,env_id):
    case=scoped('cases',key,pid)
    project_id(destination)
    if destination==pid: raise ValueError('Hãy chọn một dự án khác.')
    target=scoped('env',env_id,destination)
    if any(owner(s)==pid and key in s['ids'] for s in rows('suites')):
        raise ValueError('Hãy bỏ kịch bản khỏi luồng trước khi chuyển dự án.')
    qa_variables.check_writers(case['steps'],variable_map(destination,env_id))
    with closing(db()) as con,con:
        con.execute("UPDATE items SET v=json_set(json_remove(v,'$.order'),'$.envId',?) WHERE k='cases' AND id=?",(target['id'],key))
        con.execute("""UPDATE items SET v=json_remove(v,'$.envId','$.accountId','$.sourceId')
                       WHERE k='runs' AND json_extract(v,'$.case')=?""",(key,))
        con.execute("""UPDATE items SET v=json_set(v,'$.project',?)
                     WHERE (k='cases' AND id=?) OR (k='runs' AND json_extract(v,'$.case')=?) OR
                     (k='bugs' AND json_extract(v,'$.run') IN
                     (SELECT id FROM items WHERE k='runs' AND json_extract(v,'$.case')=?))""",
                    (destination,key,key,key))
    return {}

def run_summaries():
    with closing(db()) as con:
        return [dict(json.loads(row),changed=bool(changed)) for row,changed in con.execute(
            """SELECT json_remove(r.v,'$.steps','$.metrics','$.error'),
                      json_extract(r.v,'$.steps') != json_extract(c.v,'$.steps')
                      OR json_extract(r.v,'$.fileRevision') IS NOT json_extract(c.v,'$.fileRevision')
                      OR json_extract(r.v,'$.dataRevision') IS NOT json_extract(c.v,'$.dataRevision')
               FROM items r LEFT JOIN items c ON c.k='cases' AND c.id=json_extract(r.v,'$.case')
               WHERE r.k='runs' ORDER BY r.rowid DESC""")]
def put(k,v):
    v.setdefault('id',uid())
    if k in environments.KINDS:
        v.setdefault('project',DEFAULT)
    with closing(db()) as con,con:
        # Keep the original row position for cases without a custom order.
        sql=('INSERT INTO items VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET v=excluded.v'
             if k=='cases' else 'INSERT OR REPLACE INTO items VALUES(?,?,?)')
        con.execute(sql,(v['id'],k,dump(v)))
    return v

class Blob(c.Structure):
    _fields_=[('size',c.c_uint),('data',c.c_void_p)]
def secret(s,read=False):
    b=base64.b64decode(s) if read else s.encode()
    buf=c.create_string_buffer(b)
    src=Blob(len(b),c.addressof(buf))
    dst=Blob()
    fn=c.windll.crypt32.CryptUnprotectData if read else c.windll.crypt32.CryptProtectData
    if not fn(c.byref(src),None,None,None,None,1,c.byref(dst)): raise c.WinError()
    try:
        raw=c.string_at(dst.data,dst.size)
        return raw.decode() if read else base64.b64encode(raw).decode()
    finally: c.windll.kernel32.LocalFree(c.c_void_p(dst.data))

actions=['Mở','Bấm','Nhập','Chọn','Thấy','Bằng','Dữ liệu','Phím',
         'Chờ cố định','Chờ hiển thị','Chờ biến mất','Chờ tải trang','Chờ chuyển trang','Chờ có thể bấm',
         'Chứa','Không rỗng','Được bật','Bị vô hiệu hóa','Đã tích chọn','Số lượng',
         *steps_api.CAPTURES,'Tích','Bỏ tích','Tải tệp lên','Di chuột']
def wait_settings():
    return get('settings','timeouts') or dict(element=30,load=60,url=60)

def seconds(value):
    if not re.fullmatch('[0-9]{1,3}',str(value)) or not 1<=int(value)<=300:
        raise ValueError('Thời gian chờ phải là số nguyên từ 1 đến 300 giây')
    return int(value)

def timeout_for(step,settings):
    a=step[0]
    if a=='Dữ liệu': return None
    if a=='Chờ cố định': return seconds(step[2])
    if len(step)>=4 and step[3]!='': return seconds(step[3])
    return settings['load' if a in ('Mở','Chờ tải trang') else 'url' if a=='Chờ chuyển trang' else 'element']

def validate(steps):
    if not isinstance(steps,list) or not 1<=len(steps)<=200: raise ValueError('Cần 1–200 bước')
    for s in steps:
        if not isinstance(s,list) or (len(s) not in (3,4) and not steps_api.saves_capture(s)) or not all(isinstance(x,str) for x in s) or s[0] not in actions:
            raise ValueError('Bước không hợp lệ '+str(s))
        if s[0] not in ('Chờ cố định','Chờ tải trang') and not s[1].strip():
            raise ValueError('Thiếu đối tượng cho bước '+s[0])
        if len(s)>=4 and s[3]: seconds(s[3])
        if steps_api.saves_capture(s): qa_variables.check_name(s[2])
        if s[0]=='Chờ cố định': seconds(s[2])
        steps_api.validate_value(s[0],s[2])
        steps_api.validate_locator(s[0],s[1])
    return steps


def login_origin(url):
    scheme,host,port=origin(url)
    if ':' in host: host='['+host+']'
    return f'{scheme}://{host}'+('' if port==(443 if scheme=='https' else 80) else f':{port}')

def url_wait_target(base, value):
    value=value.strip()
    raw=urlsplit(value)
    absolute=bool(raw.scheme)
    # A standalone * in the path denotes exactly one non-empty segment.
    # Keep other glob forms (including **) on Playwright's matcher.
    parts=raw.path.split('/')
    single=('*' in parts and all(p=='*' or '*' not in p for p in parts)
            and '*' not in raw.query+raw.fragment+raw.netloc and not re.search(r'[{}\\]',value))
    if value.startswith('*') or (absolute and not single):
        return value,value
    target=urljoin(base,value)
    site=origin(target if absolute else base)
    if origin(target)!=site:
        raise ValueError('Đường dẫn tương đối phải thuộc môi trường đang chọn')
    if '*' in value and not single:
        return target,target
    wanted=urlsplit(target)
    path=wanted.path.removesuffix('/')
    pattern=re.compile('/'.join('[^/]+' if part=='*' else re.escape(part) for part in path.split('/'))) if single else None
    def matches(url):
        try:
            current=urlsplit(url)
            actual=current.path.removesuffix('/')
            return (origin(url)==site
                    and (bool(pattern.fullmatch(actual)) if pattern else actual==path)
                    and ('?' not in value.split('#')[0] or current.query==wanted.query)
                    and ('#' not in value or current.fragment==wanted.fragment))
        except ValueError:
            return False
    return target,matches

def display_url(url):
    if not isinstance(url,str) or not url:
        return 'Không xác định'
    try:
        parts=urlsplit(url)
        base=login_origin(url)+parts.path if parts.scheme else parts.path
        return base+('?…' if parts.query else '')+('#…' if parts.fragment else '')
    except ValueError:
        return 'Không xác định'

def trusted_sso(url):
    url=url.strip()
    if not url: return ''
    u=urlsplit(url)
    if (u.scheme!='https' or u.username is not None or u.path not in ('','/')
            or any(ch in url for ch in '*?#\\%') or any(ch.isspace() for ch in url)
            or u.port==0):
        raise ValueError('Chỉ nhập địa chỉ SSO dạng https://sso.example.com, không kèm đường dẫn hay tham số.')
    return login_origin(url)

def fill_account(loc,env,value):
    # Keep the checked DOM element even if a redirect occurs before fill.
    field=loc.element_handle()
    try:
        current=login_origin(field.evaluate('e=>e.ownerDocument.location.origin'))
        if current not in (login_origin(env['url']),env.get('sso')):
            raise ValueError('Khác môi trường đăng nhập. Đã chặn tự điền tại '+current)
        check_stop()
        field.fill(value)
    finally:
        field.dispose()
def target(page,template,variables=None):
    q=steps_api.locator_value(template,variables or {})
    if template.startswith(steps_api.XPATH_PREFIXES): return page.locator(q if q.startswith('xpath=') else 'xpath='+q)
    if template.startswith('role='):
        role,_,name=q[5:].partition('|')
        return page.get_by_role(role,name=name,exact=True)
    if template.startswith('css='): return page.locator(q)
    if template.startswith('label='): return page.get_by_label(q[6:],exact=True)
    if template.startswith('hint='): return page.get_by_placeholder(q[5:],exact=True)
    return page.get_by_text(q,exact=True)

def visible_only(page,loc):
    # Older Playwright releases support intersection but not filter(visible=...).
    try: return loc.filter(visible=True)
    except TypeError: return loc.and_(page.locator('css=:visible'))

def action_target(page,query,action,variables=None):
    loc=target(page,query,variables)
    return loc if action in ('Chờ biến mất','Tải tệp lên') else visible_only(page,loc)

class RunStopped(Exception):
    pass

def check_stop():
    if stop.is_set(): raise RunStopped()

def wait_with_events(page,seconds):
    # Keep Playwright dispatching navigation events even during a manual pause.
    remaining=round(seconds*1000)
    while remaining>0:
        check_stop()
        interval=min(100,remaining)
        page.wait_for_timeout(interval)
        remaining-=interval

def choose_option(page,loc,value,timeout):
    deadline=time.monotonic()+timeout
    def remaining():
        check_stop()
        return max(1,round((deadline-time.monotonic())*1000))
    identify="""(node, value) => {
        if (node.localName==='select') {
            const options=Array.from(node.options)
            const byValue=options.filter(o=>o.value===value)
            const byLabel=options.filter(o=>o.label===value)
            if (byValue.length>1 || (!byValue.length && byLabel.length>1)) return 'duplicate'
            return byValue.length?'native':byLabel.length?'label':'loading'
        }
        if (node.matches('mat-option,[role="option"]')) return 'option'
        if (node.matches('mat-select,[role="combobox"]')) return 'trigger'
        return 'unsupported'
    }"""
    kind=loc.evaluate(identify,value,timeout=remaining())
    while kind=='loading' and time.monotonic()<deadline:
        page.wait_for_timeout(min(120,remaining()))
        if time.monotonic()>=deadline: break
        kind=loc.evaluate(identify,value,timeout=remaining())
    if kind=='loading': raise ValueError('Chọn mục · Không tìm thấy tên hoặc giá trị đã nhập.')
    if kind=='duplicate': raise ValueError('Chọn mục · Có nhiều mục trùng nhau. Hãy nhập giá trị duy nhất.')
    if kind in ('native','label'):
        loc.select_option(**({'value':value} if kind=='native' else {'label':value}),timeout=remaining())
        return
    name=' '.join(value.split())
    if kind=='option':
        # A preceding step has already opened the overlay. Never toggle it again.
        if name:
            exact=page.get_by_role('option',name=name,exact=True)
            loc=loc.and_(exact)
            if not loc.count():
                raise ValueError('Chọn mục · Giá trị không khớp tên mục đã chọn.')
        loc.click(timeout=remaining())
        return
    if kind!='trigger':
        raise ValueError('Chọn mục · Đối tượng không phải danh sách hoặc mục lựa chọn.')
    if not name:
        raise ValueError('Chọn mục · Hãy nhập tên mục cần chọn vào ô Giá trị.')
    if loc.get_attribute('aria-expanded',timeout=remaining())!='true':
        loc.click(timeout=remaining())
    panel_id=loc.evaluate("e=>e.getAttribute('aria-controls') || e.getAttribute('aria-owns') || ''",
                          timeout=remaining())
    if panel_id and len(panel_id.split())==1:
        panel=page.locator('css=[id='+json.dumps(panel_id,ensure_ascii=False)+']')
    else:
        panel=visible_only(page,page.get_by_role('listbox'))
    panel.wait_for(state='visible',timeout=remaining())
    panel.get_by_role('option',name=name,exact=True).click(timeout=remaining())

def read_source(source,key):
    if not source: raise ValueError('Chưa chọn nguồn dữ liệu')
    book=openpyxl.load_workbook(DATA/source['file'],read_only=True,data_only=True)
    try:
        found=None
        for index,r in enumerate(book.active.iter_rows(min_row=2,max_col=2,values_only=True),2):
            if r[0] is None or str(r[0])!=key: continue
            if found is not None:
                raise ValueError(f'Khóa Excel trùng tại dòng {found} và {index}. Mỗi khóa chỉ được dùng một lần.')
            found=index
            value='' if r[1] is None else str(r[1])
        if found is not None: return value
        raise ValueError('Không có khóa '+key)
    finally: book.close()
def playback_options(data):
    if data.get('hidden') or not data.get('watch'): return (0,0)
    delay,hold=data.get('delay',2),data.get('hold',15)
    if delay not in (0.5,1,2,3,5,10) or hold not in (0,5,10,15,30,60,120,300):
        raise ValueError('Thời gian xem chậm không hợp lệ')
    return delay,hold

def run_case(browser,case,config,playback=(0,0),shared_page=None,flow=None,variables=None,files=None,skip_reason=''):
    if variables is None: variables=qa_variables.Runtime()
    delay,hold=playback
    paused=0
    env,acc,source=config
    ctx=browser.new_context() if shared_page is None and not skip_reason else None
    page=ctx.new_page() if ctx else shared_page
    settings=wait_settings()
    if not skip_reason: page.set_default_timeout(settings['load']*1000)
    t=time.monotonic()
    result=dict(name=case['name'],case=case['id'],env=env['name'],account=acc.get('name',''),date=time.strftime('%Y-%m-%d %H:%M:%S'),status='Đạt',error='',shot='',steps=case['steps'])
    pwd=secret(acc['secret'],True) if acc.get('secret') and not skip_reason else ''
    if case.get('fileRevision'): result['fileRevision']=case['fileRevision']
    if case.get('dataRevision'): result['dataRevision']=case['dataRevision']
    result.update(project=owner(case),envId=env['id'],accountId=acc.get('id',''),sourceId=source.get('id',''))
    expected={'Thấy':'Hiển thị','Bấm':'Bấm được','Mở':'Mở được trang','Chọn':'Chọn được mục',
              'Nhập':'Điền được ô','Phím':'Gửi được phím'}
    expected.update({'Chờ hiển thị':'Hiển thị','Chờ biến mất':'Ẩn hoặc không còn trên trang',
                     'Chờ tải trang':'Trang tải xong','Chờ chuyển trang':'URL khớp mẫu','Chờ có thể bấm':'Có thể bấm'})
    expected.update(steps_api.STATES)
    expected.update({'Không rỗng':'Có nội dung','Lưu biến':'Lưu được giá trị','Tích':'Đã tích',
                     'Bỏ tích':'Chưa tích','Di chuột':'Đã di chuột','Tải tệp lên':'Đã gắn tệp'})
    metrics=result['metrics']=[dict(status='Chưa chạy',ms=None,timeout=timeout_for(s,settings),
        expected=expected.get(s[0],s[2]),actual='') for s in case['steps']]
    def clean(value):
        return (value.replace(pwd,'***') if pwd else value)[:500]
    n=0
    loc=None
    a=q=''
    previous=PreviousControl()
    protected=getattr(variables,'protected',False)
    private=set()
    pending={}
    outputs=qa_variables.outputs(case['steps'])
    captures=qa_variables.captures(case['steps'])
    readiness=None
    navigation=None
    refs=qa_variables.references(case['steps'],inputs_only=True)
    if isinstance(variables,qa_variables.Runtime):
        missing=refs & variables.failed_outputs
        if missing:
            skip_reason='Chưa thu thập thành công '+', '.join(sorted(missing))+'. Đã bỏ qua giá trị cũ.'
    try:
        if flow: result.update(flow)
        if skip_reason:
            result.update(status='Bỏ qua',reason=skip_reason)
            return result
        check_stop()
        if refs or outputs:
            records=variable_map(owner(case),env['id'])
            qa_variables.check_writers(case['steps'],records)
            runtime=variables if isinstance(variables,qa_variables.Runtime) else qa_variables.Runtime()
            protected=protected or any(records[name]['sensitive'] for name in refs.intersection(records))
            private=runtime.load(records.values(),refs,secret)
            protected=runtime.protected
            if runtime is not variables: variables.update(runtime)
        if outputs and protected:
            raise ValueError('Không lưu dữ liệu thu thập từ phiên dùng biến nhạy cảm.')
        readiness=qa_wait.Readiness(page)
        if not flow or flow['position']==1:
            page.goto(env['url'],wait_until='domcontentloaded')
        navigation=qa_wait.NavigationLog(page,env['url'],case['steps'])
        for n,step in enumerate(case['steps'],1):
            loc=None
            job.update(step=n,stepCount=len(case['steps']))
            a,q,v=step[:3]
            metric=metrics[n-1]
            check_stop()
            navigation.begin(metric)
            if delay:
                job['message']=f"{case['name']} · Sắp chạy bước {n} · {a}"
                before=time.monotonic()
                wait_with_events(page,delay)
                metric['navigation']['pauseMs']=round((time.monotonic()-before)*1000)
                paused+=time.monotonic()-before
                check_stop()
            started=time.monotonic()
            try:
                job['message']=f"{case['name']} · Bước {n} · {a}"
                if a in qa_wait.INTERACTIONS:
                    readiness.wait(started,metric['timeout'],check_stop)
                    check_stop()
                if isinstance(variables,qa_variables.Runtime) and variables.imported:
                    used=qa_variables.references([step])
                    if used & variables.imported and origin(page.url)!=origin(env['url']):
                        raise ValueError('Không dùng biến chia sẻ trên trang khác môi trường.')
                sensitive_input=False
                if steps_api.accepts_variables(a,v):
                    sensitive_input=bool(private.intersection(steps_api.VARIABLE.findall(v)))
                    if sensitive_input and a in ('Nhập','Chọn','Phím') and origin(page.url)!=origin(env['url']):
                        raise ValueError('Không gửi biến nhạy cảm sang trang khác môi trường.')
                    v=steps_api.resolve(v,variables)
                    if a in ('Bằng','Chứa','Số lượng','Dữ liệu'): metric['expected']=clean(v)
                if metric['timeout']:
                    budget=metric['timeout']
                    if a in qa_wait.INTERACTIONS:
                        budget=max(.001,budget-(time.monotonic()-started))
                    page.set_default_timeout(budget*1000)
                    job['message']+=f" · {metric['timeout']} giây"
                if a=='Chờ cố định':
                    wait_with_events(page,metric['timeout'])
                    continue
                if a=='Chờ tải trang':
                    page.wait_for_load_state('load')
                    readiness.last_url=None
                    continue
                if a=='Chờ chuyển trang':
                    target,matcher=url_wait_target(env['url'],q)
                    metric['expected']=clean(display_url(target))
                    page.wait_for_url(matcher,wait_until='commit')
                    readiness.last_url=None
                    metric['actual']=clean(display_url(page.url))
                    continue
                if a=='Mở':
                    url=urljoin(env['url'],q)
                    if origin(url)!=origin(env['url']): raise ValueError('Khác môi trường')
                    page.goto(url,wait_until='domcontentloaded')
                    readiness.last_url=None
                    continue
                if a=='Dữ liệu':
                    actual=read_source(source,q)
                    metric['actual']=clean(actual)
                    if actual!=v: raise steps_api.Mismatch(actual)
                    continue
                if a in steps_api.CAPTURES:
                    metric['expected']='Thu thập {{'+v+'}}'
                    if a!='Lấy ID từ URL': loc=action_target(page,q,a,variables)
                    variables.pop(v,None)
                    value=steps_api.collect(page,loc,a,q,metric['timeout'],stop,env['url'])
                    if isinstance(variables,qa_variables.Runtime) and v in variables.offers:
                        if origin(page.url)!=origin(env['url']):
                            variables.local_only.add(v)
                        if pwd and pwd in value:
                            variables.local_only.add(v)
                            variables.protected=protected=True
                    if steps_api.saves_capture(step):
                        if pwd and pwd in value:
                            protected=True
                            raise ValueError('Không lưu dữ liệu chứa mật khẩu.')
                        if origin(page.url)!=origin(env['url']):
                            raise ValueError('Chỉ lưu dữ liệu từ đúng môi trường đang chạy.')
                        pending[v]=(value,n)
                    variables[v]=value
                    metric['actual']='Đã lấy {{'+v+'}}'
                    continue
                loc=action_target(page,q,a,variables)
                track_next=(not protected and n<len(case['steps']) and
                            case['steps'][n][0] in ('Chờ chuyển trang','Chờ tải trang','Thấy','Chờ hiển thị'))
                if a=='Bấm':
                    if track_next: previous.remember(page,loc,a,n)
                    check_stop()
                    loc.click()
                elif a=='Di chuột': loc.hover()
                elif a in ('Tích','Bỏ tích'): loc.set_checked(a=='Tích')
                elif a=='Tải tệp lên':
                    if origin(page.url)!=origin(env['url']): raise ValueError('Khác môi trường tải tệp.')
                    ref=case.get('fixedFiles',{}).get(str(n-1))
                    if ref:
                        path=steps_api.fixed_path(DATA,ref)
                        loc.set_input_files(steps_api.file_payload(v,path.read_bytes()))
                    else:
                        if not files or v not in files: raise ValueError('Chưa chọn tệp '+v)
                        loc.set_input_files(files[v])
                elif a=='Nhập':
                    if step[2] in ('{{user}}','{{pass}}'):
                        loc.wait_for()
                        if not acc: raise ValueError('Chưa chọn tài khoản cho môi trường này')
                        fill_account(loc,env,pwd if v=='{{pass}}' else acc['user'])
                    elif sensitive_input: fill_account(loc,env,v)
                    else: loc.fill(v)
                elif a=='Chọn': choose_option(page,loc,v,budget)
                elif a=='Phím': loc.press(v)
                elif a in ('Thấy','Chờ hiển thị'):
                    loc.wait_for()
                    if track_next: previous.remember(page,loc,a,n)
                elif a=='Chờ biến mất': loc.wait_for(state='hidden')
                elif a=='Chờ có thể bấm': loc.click(trial=True)
                elif a in steps_api.READS:
                    actual=steps_api.read_until(loc,a,v,metric['timeout'],stop)
                    metric['actual']=clean(actual)
                else: raise ValueError('Thao tác chưa được hỗ trợ.')
            except Exception:
                check_stop()
                metric['status']='Lỗi'
                raise
            finally:
                navigation.end()
                metric['ms']=round((time.monotonic()-started)*1000)
                if metric['status']!='Lỗi':
                    check_stop()
                    metric['status']='Đạt'
                    if a not in steps_api.READS and a not in steps_api.CAPTURES and a not in ('Dữ liệu','Chờ chuyển trang'):
                        metric['actual']=metric['expected']
        check_stop()
        if pending:
            try:
                save_captures(owner(case),env['id'],pending)
            except Exception:
                n=max(index for _,index in pending.values())
                metric=metrics[n-1]
                metric.update(status='Lỗi',actual='Chưa lưu vào Dữ liệu kiểm thử')
                a,q=case['steps'][n-1][:2]
                loc=None
                raise
            for name,(_,index) in pending.items():
                metrics[index-1]['actual']='Đã lưu {{'+name+'}} vào Dữ liệu kiểm thử'
        if isinstance(variables,qa_variables.Runtime):
            variables.failed_outputs.difference_update(captures)
    except RunStopped:
        result.update(status='Đã dừng',reason='Đã dừng theo yêu cầu.',stoppedStep=n)
        if n: metrics[n-1].update(status='Đã dừng',actual='Đã dừng')
    except Exception as e:
        raw=str(e)
        msg=(raw.replace(pwd,'***') if pwd else raw)[:4000]
        result['failureGroup']=steps_api.failure_group(a,e)
        if isinstance(e,qa_wait.PageBusy):
            result['pageBusy']=True
            metric['actual']='Trang chưa sẵn sàng'
        if n:
            if isinstance(e,steps_api.Mismatch):
                metric['actual']=clean(raw) or '(trống)'
                msg='Kết quả chưa đúng điều kiện '+a+'.'
            elif a=='Chờ chuyển trang':
                metric['actual']=clean(display_url(page.url))
                if 'Timeout' in msg:
                    msg=f"Page.wait_for_url: Timeout {metric['timeout']*1000}ms exceeded."
            elif 'strict mode violation' in msg:
                metric.update(expected='Khớp đúng 1 đối tượng',actual='Khớp nhiều đối tượng')
            elif 'Timeout' in msg:
                metric['actual']='Quá thời gian chờ'
            elif not metric['actual'] and not msg.startswith('Dự kiến '):
                metric['actual']='Không hoàn tất'
        result.update(failedStep=n,status='Lỗi',error=f'Bước {n} · '+msg)
        if not protected:
            timeout=metrics[n-1]['timeout'] if n and 'Timeout' in raw else None
            result.update(capture(page,DATA,loc,a,q,n,previous=previous,timeout=timeout))
    finally:
        if navigation: navigation.close()
        if readiness: readiness.close()
        previous.clear()
        if result['status']!='Đạt':
            if isinstance(variables,qa_variables.Runtime):
                variables.failed_outputs.update(captures)
            for name in captures: variables.pop(name,None)
        if protected:
            result['protected']=True
            for metric in metrics:
                if metric['status']!='Chưa chạy':
                    metric.update(expected='••••',actual='••••')
            if result['error']:
                result['error']=f"Bước {n} · {result['failureGroup']}. Đã ẩn chi tiết và ảnh vì có dữ liệu nhạy cảm."
        result['seconds']=round(time.monotonic()-t-paused,2)
        put('runs',result)
        if hold and result['status']!='Bỏ qua' and not stop.is_set():
            job['message']=f"{case['name']} · {result_label(result['status'])} · Giữ Chrome {hold} giây"
            stop.wait(hold)
        if ctx: ctx.close()
    return result

def picker_script():
    rules=(WEB/'locator-risk.js').read_text(encoding='utf8')
    picker=(WEB/'picker.js').read_text(encoding='utf8')
    return '(()=>{\n'+rules+';\n'+picker+'\n})()'

def locator_hints(element):
    # The site can replace functions in the page. Accept known categories only.
    try:
        options={'timeout':800} if isinstance(element,Locator) else {}
        flags=element.evaluate('e=>window.__qaRisks?.(e)',**options)
    except Exception:
        return {}
    allowed=('id','attribute','class','route','code','value')
    risks=[key for key in allowed if key in flags] if isinstance(flags,list) else []
    return {'risks':risks} if risks else {}

def inspect_page(page,env,data,initial=True):
    page.set_default_timeout(wait_settings()['load']*1000)
    picking=data['op']=='pick'
    if initial:
        page.add_init_script(script=picker_script())
        page.goto(env['url'],wait_until='domcontentloaded')
    action=data.get('action','Thấy')
    if not picking:
        if action in steps_api.CAPTURES and data.get('preview'):
            query=data['query']
            loc=None if action=='Lấy ID từ URL' else action_target(page,query,action,data.get('locatorVariables'))
            value=steps_api.collect(page,loc,action,query,2,stop,env['url'])
            return dict(preview=value[:160]+('…' if len(value)>160 else ''))
        loc=target(page,data['query'],data.get('locatorVariables'))
        if action=='Số lượng':
            return dict(count=visible_only(page,loc).count(),collection=True)
        for _ in range(30):
            if stop.is_set() or loc.count(): break
            page.wait_for_timeout(200)
        count=loc.count()
        if action=='Tải tệp lên' and count==1:
            return dict(count=1,fileInput=loc.evaluate("e=>e.matches('input[type=file]')"))
        if count<=1:
            return dict(count=count,visible=count==1 and loc.is_visible(),**(locator_hints(loc) if count else {}))
        shown=visible_only(page,loc)
        visible_count=shown.count()
        if visible_count<=1 or action=='Chờ biến mất':
            return dict(count=count,visibleCount=visible_count,
                        visible=visible_count==1 and action!='Chờ biến mất',
                        **(locator_hints(shown) if visible_count==1 else {}))
        if data.get('locatorVariables'):
            raise ValueError(f'Có {visible_count} phần tử khớp biến. Hãy bổ sung điều kiện để định vị duy nhất.')
        if visible_count>100:
            raise ValueError(f'Có {visible_count} phần tử đang hiện. Dùng nút ◎ để chọn chính xác hơn.')
    page.bring_to_front()
    try:
        if picking:
            page.evaluate('action=>window.__qaPicker(true,action)',action)
            job['message']='Bấm để chọn · F2 để đăng nhập hoặc thao tác trên trang'
        else:
            marked=shown.evaluate_all('(nodes,action)=>window.__qaMarkMatches(nodes,action)',action)
            if not marked: raise ValueError('Trang vừa thay đổi. Hãy kiểm tra lại.')
            job['message']=f'{marked} phần tử đang hiện · Bấm trực tiếp vào mục có số trên Chrome · Esc để hủy'
        result=pick_element(page,action)
        if not picking: result['matched']=marked
        return result
    finally:
        if not page.is_closed():
            page.evaluate('window.__qaPicker(false)')

def pick_element(page,action='Thấy'):
    until=time.monotonic()+300
    while not stop.is_set() and not page.is_closed() and time.monotonic()<until:
        page.wait_for_timeout(150)
        try:
            state=page.evaluate('window.__qaCancelled ? -1 : Number(!!window.__qaSelected)')
            if not state: continue
            if state==-1: return dict(cancelled=True)
            element=page.evaluate_handle('window.__qaSelected')
        except Exception:
            if page.is_closed(): break
            continue
        try:
            if action in steps_api.CAPTURES and action!='Lấy ID từ URL':
                return capture_target(page,element,action)
            candidates=element.evaluate('(e)=>window.__qaCandidates(e)')
            hints=locator_hints(element)
            result=verified_locators(page,element,candidates,action)
            try:
                markup=element.evaluate('(e)=>window.__qaMarkup(e)')
            except Exception:
                markup=''
        finally:
            element.dispose()
        return dict(options=result,**hints,requiresConfirmation=bool(result and positional_locator(result[0])),
                    markup=markup if isinstance(markup,str) and len(markup)<=24000 else '')
    raise ValueError('Đã hủy hoặc hết thời gian chọn.')

def capture_target(page,element,action):
    raw=steps_api.capture_value(element.evaluate(steps_api.READ_VALUE),action)
    if action in steps_api.MESSAGE_ACTIONS and not raw:
        raise ValueError('Chưa nhận diện được mã. Chọn lại phần tử hoặc đổi nguồn giữa Mã thông báo và Mã số.')
    data=element.evaluate('e=>window.__qaCaptureTargets(e)')
    choices=data.get('candidates',[])
    candidates=[q for q in choices[:42] if isinstance(q,str) and q.startswith(('css=','label='))
                and len(q)<500 and not positional_locator(q) and '{{' not in q]
    row,base=data.get('row',''),data.get('base','')
    if (row.startswith('xpath=') and row.count('__QA_ROW_KEY__')==1 and len(row)<1500
            and base.startswith('xpath=') and len(base)<1500):
        loc=action_target(page,base,action)
        match=loc.evaluate_all("""(nodes,e)=>{
            const row=e.closest('tr,mat-row,[role=row]')
            return {valid:nodes.includes(e)&&nodes.filter(n=>row.contains(n)).length===1,
                    multiple:nodes.length>1}
        }""",element)
        if match['valid']:
            # Per-record IDs may look stable while only identifying today's row.
            candidates=[] if match['multiple'] else [base]
        else:
            row=''
    else:
        row=''
    options=verified_locators(page,element,candidates,action)
    return dict(capture=True,options=options,row=row,preview=raw[:160]+('…' if len(raw)>160 else ''),
                **locator_hints(element))


def positional_locator(query):
    return bool(re.search(r':nth-(?:last-)?(?:of-type|child)\s*\(|^css=html\s*>|^css=.*\s>\s|^(?:xpath=)?/html(?:/|\[)|^(?:xpath=|//).*\[\s*\d+\s*\]',query,re.I))

def verified_locators(page,element,candidates,action='Thấy'):
    result,visible_matches=[],[]
    queries=[q for q in candidates[:42] if isinstance(q,str)]
    for query in sorted(queries,key=positional_locator):
        if stop.is_set(): return []
        if len(result)>=6 or ((result or visible_matches) and positional_locator(query)): break
        if query in result or query in visible_matches: continue
        try:
            loc=target(page,query)
            count=loc.count()
            filtered=count>1 and action not in ('Chờ biến mất','Tải tệp lên') and not positional_locator(query)
            if filtered:
                loc=visible_only(page,loc)
                count=loc.count()
            if count==1 and loc.evaluate('(node, e)=>node===e',element,timeout=800):
                if filtered and query.startswith('css=') and ',' not in query and not query.endswith(':visible'):
                    query+=':visible'
                    final=target(page,query)
                    if final.count()!=1 or not final.evaluate('(node, e)=>node===e',element,timeout=800):
                        continue
                (visible_matches if filtered else result).append(query)
        except Exception: continue
    return (result+visible_matches)[:6]

class EditorBrowser:
    """Keep all synchronous Playwright calls on the thread that opened the tab."""
    def __init__(self,env,pid):
        self.env=env
        self.project=pid
        self.key=uid()
        self.requests=queue.Queue()
        self.closed=False
        self.picking=False

    def matches(self,d,pid):
        return (not self.closed and self.project==pid and self.key==d.get('editorKey')
                and self.env['id']==d.get('env'))

    def close(self):
        self.closed=True
        self.requests.put(None)

    def serve(self,first):
        current=first
        error='Chrome đã đóng. Hãy chọn lại.'
        try:
            with sync_playwright() as p:
                browser=p.chromium.launch(channel='chrome',headless=False)
                page=browser.new_page()
                page.expose_function('__qaPickPending',lambda: self.picking)
                initial=True
                while True:
                    if current is not None:
                        self.picking=(current.get('action') or 'Thấy') if current['op']=='pick' else False
                        try:
                            result=inspect_page(page,self.env,current,initial)
                            message='Hoàn tất'
                        except Exception as exc:
                            result=None
                            message='Chrome đã đóng. Bấm chọn lại để mở phiên mới.' if page.is_closed() else str(exc)[:500]
                            if initial and page.url in ('about:blank','chrome-error://chromewebdata/'): self.closed=True
                        finally:
                            self.picking=False
                        initial=False
                        with lock:
                            if page.is_closed(): self.closed=True
                            job.update(result=result,message=message,busy=False)
                            current=None
                    if self.closed: break
                    try:
                        current=self.requests.get(timeout=.25)
                    except queue.Empty:
                        page.wait_for_timeout(10)
                        if page.is_closed(): break
                browser.close()
        except Exception as exc:
            error=str(exc)[:500]
        finally:
            with lock:
                self.closed=True
                if editor is self and job.get('busy') and job.get('mode') in ('pick','check'):
                    job.update(busy=False,result=None,message=error)

editor=None

def close_editor():
    global editor
    if editor:
        editor.close()
        editor=None

def run_batch(browser,data,config,offset=0,outcomes=None,variables=None,skip_reason=''):
    flow=data.get('flow')
    if flow and variables is None: variables=qa_variables.Runtime()
    files=data.get('files',{})
    ids=data['ids']
    total=len(ids)
    playback=playback_options(data)
    ctx=browser.new_context() if flow and not skip_reason else None
    results=[]
    batch=uid()
    try:
        page=ctx.new_page() if ctx else None
        for number,key in enumerate(ids,1):
            if stop.is_set(): break
            case=scoped('cases',key,data.get('project',DEFAULT))
            job.update(current=offset+number,step=0,stepCount=0,message=case['name'])
            meta=dict(batch=batch,flowName=flow['name'],position=number,flowSize=total) if flow else None
            if flow and flow.get('id'): meta['suiteId']=flow['id']
            if flow and variables.imported: meta['received']=sorted(variables.imported)
            result=run_case(browser,case,config,playback,page,meta,variables,files,skip_reason)
            results.append(result)
            if '_reportRows' in data:
                data['_reportRows'].append(result)
            job['completed']=offset+number
            if flow and result['status']=='Lỗi' and flow['stopOnError']: break
    finally:
        if ctx: ctx.close()
    if flow:
        failed=sum(r['status']=='Lỗi' for r in results)
        stopped=sum(r['status']=='Đã dừng' for r in results)
        skipped=sum(r['status']=='Bỏ qua' for r in results)
        passed=sum(r['status']=='Đạt' for r in results)
        remaining=total-len(results)
        status='Đã dừng' if stopped or (remaining and stop.is_set()) else 'Lỗi' if failed else 'Bỏ qua' if skipped else 'Đạt'
        summary=f"{status} · Đạt {passed}/{total} · Lỗi {failed} · Chưa chạy {remaining}"
        if skipped: summary+=f' · Bỏ qua {skipped}'
        with closing(db()) as con,con:
            con.executemany("UPDATE items SET v=json_set(v,'$.flowResult',?,'$.flowStatus',?) WHERE k='runs' AND id=?",
                            [(summary,status,r['id']) for r in results])
        if outcomes is not None:
            outcomes.append(status)
            job['skipped']+=remaining+skipped
            job['completed']=offset+total
        return flow['name']+' · '+result_label(summary)

def run_suites(browser,data,config):
    queue=data['suiteQueue']
    shared={}
    protected=set()
    skipped=[]
    outcomes=[]
    offset=0
    job.update(skipped=0,suiteTotal=len(queue))
    for number,suite in enumerate(queue,1):
        if stop.is_set(): break
        job.update(suiteNumber=number,suiteName=suite['name'])
        needs=suite['_needs']
        missing=needs-shared.keys()
        request=dict(data,ids=suite['ids'],flow=suite)
        if missing:
            names=', '.join(sorted(missing))
            summary=run_batch(browser,request,config,offset,outcomes,skip_reason='Không nhận được biến '+names+' từ luồng trước.')
            offset+=len(suite['ids'])
            skipped.append(suite['name']+' (thiếu '+names+')')
            continue
        variables=qa_variables.Runtime()
        variables.receive(shared,needs,protected)
        variables.offers=suite['_offers']
        summary=run_batch(browser,request,config,offset,outcomes,variables)
        offset+=len(suite['ids'])
        if outcomes[-1]=='Đạt' and suite['_offers'] and not stop.is_set():
            values=variables.transferable(suite['_offers'],config[1])
            shared.update(values)
            if variables.protected: protected.update(values)
    if not outcomes: return 'Đã dừng'
    if len(queue)==1: return summary
    passed=outcomes.count('Đạt')
    failed=outcomes.count('Lỗi')
    return (f"Luồng · PASS {passed}/{len(queue)} · FAIL {failed} · SKIPPED {outcomes.count('Bỏ qua')}"+
            (f" · STOPPED {outcomes.count('Đã dừng')} · NOT RUN {len(queue)-len(outcomes)}" if stop.is_set() else '')+
            (' · Bỏ qua '+', '.join(skipped) if skipped else ''))

def worker(data):
    started=time.monotonic()
    failed=False
    data['_reportRows']=[]
    try:
        env=required_env(data)
        pid=owner(data)
        acc=scoped('accounts',data['account'],pid) if data.get('account') else {}
        if acc and acc['env']!=env['id']: raise ValueError('Sai môi trường tài khoản')
        source=scoped('sources',data['source'],pid) if data.get('source') else {}
        if source and source.get('envId')!=env['id']: raise ValueError('Sai môi trường dữ liệu.')
        config=env,acc,source
        summary=None
        with sync_playwright() as p:
            browser=p.chromium.launch(channel='chrome',headless=data.get('hidden',False))
            if data['op']=='record':
                page=browser.new_page()
                page.set_default_timeout(wait_settings()['load']*1000)
                def capture(src,s):
                    if src['frame']==page.main_frame and origin(page.url)==origin(env['url']) and len(job['steps'])<200:
                        job['steps'].append(validate([s])[0])
                page.expose_binding('qaCapture',capture)
                page.add_init_script(path=WEB/'record.js')
                page.goto(env['url'],wait_until='domcontentloaded')
                job['message']='Đang ghi thao tác trên Chrome'
                while not stop.is_set() and not page.is_closed(): page.wait_for_timeout(200)
            elif data.get('suiteQueue'):
                summary=run_suites(browser,data,config)
            else:
                summary=run_batch(browser,data,config)
            browser.close()
        job['message']=summary or ('Đã dừng' if stop.is_set() else 'Hoàn tất')
    except Exception as e:
        failed=True
        job['message']=str(e)[:500]
    finally:
        if data['op']=='run':
            pid=data.get('project',DEFAULT)
            try:
                flows=data.get('suiteQueue') or ([data['flow']] if data.get('flow') else [])
                report=dict(project=qa_telegram.title(next(p['name'] for p in projects() if p['id']==pid)),
                            env=qa_telegram.title(env['name']),flows=[qa_telegram.title(f['name']) for f in flows],
                            rows=[qa_telegram.entry(r) for r in data['_reportRows']],
                            total=len(data['ids']),failed=failed,stopped=stop.is_set(),
                            date=time.strftime('%d/%m/%Y %H:%M:%S'),seconds=time.monotonic()-started)
                qa_telegram.schedule(DATA,pid,env['id'],report,secret,env.get('legacyEnv'))
            except Exception:
                qa_telegram.delivery[pid]='Không chuẩn bị được báo cáo Telegram.'
        job['busy']=False

def excel(kind, records=None):
    if records is None and kind in ('cases','runs'):
        records=rows(kind)
    return workbook(kind, records)


AI_KEY = ROOT/'.secrets'/'openai.dpapi'
ai_lock = threading.Lock()


def ai_status():
    saved = AI_KEY.is_file()
    env = bool(os.getenv('OPENAI_API_KEY','').strip())
    return dict(ai=saved or env,aiSaved=saved,aiEnv=env)


def ai_key():
    if AI_KEY.is_file():
        try:
            return secret(AI_KEY.read_text('ascii'),True)
        except (OSError,ValueError):
            raise ValueError('Không đọc được khóa trên máy này. Hãy thay khóa trong Cài đặt chung → Trợ lý AI.') from None
    return os.getenv('OPENAI_API_KEY','').strip()


def openai_request(key,payload=None):
    if not key:
        raise ValueError('Hãy nhập API Key trong Cài đặt chung → Trợ lý AI.')
    if not re.fullmatch(r'[!-~]{1,1024}',key):
        raise ValueError('API Key không hợp lệ. Hãy kiểm tra khoảng trắng và ký tự xuống dòng.')
    model=os.getenv('QA_MODEL') or 'gpt-4o-mini'
    headers={'Authorization':'Bearer '+key}
    try:
        if payload is None:
            r=requests.get('https://api.openai.com/v1/models/'+quote(model,safe=''),
                           headers=headers,timeout=12,allow_redirects=False)
        else:
            r=requests.post('https://api.openai.com/v1/chat/completions',headers=headers,
                            json=dict(payload,model=model),timeout=60,allow_redirects=False)
    except requests.RequestException:
        raise ValueError('Không thể kết nối OpenAI. Hãy kiểm tra mạng và thử lại.') from None
    if r.status_code!=200:
        errors={401:'API Key không hợp lệ hoặc đã bị thu hồi.',
                403:'Khóa chưa có quyền thực hiện yêu cầu này. Kiểm tra quyền truy cập OpenAI.',
                404:'Không truy cập được mô hình AI đã cấu hình.',
                429:'Đã đạt giới hạn yêu cầu hoặc hạn mức API. Hãy kiểm tra tài khoản OpenAI.'}
        raise ValueError(errors.get(r.status_code,'OpenAI chưa xử lý được yêu cầu. Hãy thử lại sau.'))
    try:
        data=r.json()
        if payload is None and data.get('id')!=model:
            raise ValueError()
        return data
    except (AttributeError,ValueError):
        raise ValueError('Không xác minh được phản hồi từ OpenAI.') from None


def configure_ai(d):
    with ai_lock:
        if d['op']=='forgetAI':
            AI_KEY.unlink(missing_ok=True)
        else:
            key=d.get('key','')
            if not isinstance(key,str):
                raise ValueError('API Key không hợp lệ.')
            key=key.strip()
            if d['op']=='testAI' and 'key' not in d:
                key=ai_key()
            openai_request(key)
            if d['op']=='saveAI':
                AI_KEY.parent.mkdir(exist_ok=True)
                temp=AI_KEY.with_suffix('.tmp')
                temp.write_text(secret(key),'ascii')
                temp.replace(AI_KEY)
        return ai_status()


def ai(d):
    key=ai_key()
    prompt="""Viết kịch bản QA. Trả duy nhất JSON {"steps":[["Bấm","Lưu","",""]]}.
Mỗi bước 4 chuỗi: hành động, đối tượng, giá trị, timeout (trống hoặc 1-300 giây). Giữ timeout cũ nếu không yêu cầu đổi. Hành động hợp lệ Mở (đường dẫn), Bấm, Nhập, Chọn (value), Thấy, Bằng, Dữ liệu (khóa Excel), Phím, Chờ biến mất, Chờ có thể bấm, Chờ chuyển trang (đối tượng là URL hoặc mẫu **/home**), Chờ tải trang (không đối tượng), Chờ cố định (không đối tượng, giá trị là số giây 1-300).
Có thể dùng Chứa, Không rỗng, Được bật, Bị vô hiệu hóa, Đã tích chọn, Số lượng (đếm phần tử hiển thị), Tích, Bỏ tích, Di chuột, Tải tệp lên (giá trị là tên gợi nhớ, không phải đường dẫn), Lưu biến (giá trị là tên biến, dùng {{ten_bien}} trong giá trị bước sau).
Các bước Lưu biến, Lấy mã thông báo, Lấy ID từ URL có thể có chuỗi thứ 5 "Dữ liệu kiểm thử" để lưu khi kịch bản PASS. Giữ nguyên phạm vi lưu của bước cũ. Mặc định bước mới chỉ dùng trong lượt chạy, không thêm chuỗi thứ 5 nếu người dùng không yêu cầu lưu lâu dài.
Lấy mã thông báo dùng cho mã gồm chữ và số. Lấy mã số dùng cho mã chỉ có chữ số, hỗ trợ cùng phạm vi lưu.
Đối tượng là chữ chính xác hoặc role=button|Tên, label=nhãn, hint=placeholder, css=selector. Dùng {{user}}, {{pass}} cho đăng nhập. Chọn nhận tên hiển thị hoặc value. Ưu tiên kiểm tra kết quả nghiệp vụ sau thao tác. Sửa theo mô tả nếu có bước cũ."""
    response=openai_request(key,dict(response_format={'type':'json_object'},
        messages=[dict(role='system',content=prompt),dict(role='user',content=d['prompt'])]))
    return validate(json.loads(response['choices'][0]['message']['content'])['steps'])

def retention():
    return get('settings','retention') or dict(auto=False,days=90,photos=30)

def clear_runs(d, automatic=False):
    protected={b.get('run') for b in rows('bugs')}
    records=[r for r in rows('runs') if automatic or owner(r)==d.get('project',DEFAULT)]
    if automatic:
        policy=retention()
        if not policy['auto']: return {}
        active={p['id'] for p in projects()}
        records=[r for r in records if owner(r) in active]
        def expired(r,key):
            return r['date'] < time.strftime('%Y-%m-%d %H:%M:%S',time.localtime(time.time()-86400*policy[key]))
        targets=[r for r in records if r['id'] not in protected and expired(r,'days')]
        photos=[r for r in records if r['id'] not in protected and r['shot'] and expired(r,'photos')]
    else:
        ids=set(d['ids'])
        targets=[r for r in records if r['id'] in ids]
        if not ids or len(targets)!=len(ids) or ids & protected:
            raise ValueError('Kết quả đã thay đổi hoặc đang gắn với phiếu lỗi. Hãy tải lại trang.')
        photos=[r for r in targets if r['shot'] and d.get('shots')]
    ids={r['id'] for r in targets}
    if not targets and not photos: return {}
    event=dict(id=uid(),date=time.strftime('%Y-%m-%d %H:%M:%S'),auto=automatic,
               ids=sorted(ids),photos=sorted(shot_files(photos)),backup='')
    if d.get('backup'):
        event['backup']='runs-'+event['id']+'.xlsx'
        (DATA/event['backup']).write_bytes(excel('runs',targets))
    with closing(db()) as con,con:
        con.executemany("DELETE FROM items WHERE k='runs' AND id=?",[(i,) for i in ids])
        for r in photos:
            if r['id'] not in ids:
                con.execute("UPDATE items SET v=? WHERE k='runs' AND id=?",(dump(dict(r,shot='',originalShot='',markKind='')),r['id']))
        con.execute("INSERT INTO items VALUES(?, 'audit', ?)",(event['id'],dump(event)))
    failed=0
    for name in set(event['photos'])-shot_files(run_summaries()):
        try: (DATA/name).unlink(missing_ok=True)
        except OSError: failed+=1
    return dict(count=len(ids),failed=failed,backup=event['backup'])

def cleanup_loop():
    while True:
        try:
            with lock:
                if not switching_version() and not job['busy']: clear_runs({},True)
        except Exception as e: print('Lỗi dọn lịch sử',e)
        time.sleep(3600)

def check_document_url(url):
    message='Hãy nhập liên kết HTTPS đầy đủ, không kèm tài khoản hoặc mật khẩu.'
    if not isinstance(url,str) or len(url)>8192 or re.search(r'[\s\\\x00-\x1f\x7f]',url):
        raise ValueError(message)
    try:
        parsed=urlsplit(url)
        valid=(parsed.scheme=='https' and parsed.hostname and parsed.username is None
               and '%' not in parsed.netloc and parsed.port!=0)
    except ValueError:
        valid=False
    if not valid: raise ValueError(message)

def save_document(d,pid,old):
    name=d['name'].strip()
    note=d.get('note','').strip()
    if not name or len(name)>255: raise ValueError('Tên tài liệu cần từ 1 đến 255 ký tự.')
    if len(note)>1000: raise ValueError('Ghi chú tối đa 1.000 ký tự.')
    doc=dict(id=old.get('id') or uid(),project=pid,name=name,note=note)
    if d['op']=='upload':
        if old: raise ValueError('Hãy tạo tài liệu mới khi tải tệp mới.')
        ext=Path(d.get('filename',name)).suffix.lower()
        doc['file']=uid()+ext
        if not DOCUMENT_FILE.fullmatch(doc['file']): raise ValueError('Chỉ nhận tệp Word hoặc PDF.')
        raw=base64.b64decode(d['content'],validate=True)
        if not 0<len(raw)<=20_000_000: raise ValueError('Tệp trống hoặc vượt 20 MB.')
        path=DATA/doc['file']
        try:
            path.write_bytes(raw)
            return put('docs',doc)
        except Exception:
            path.unlink(missing_ok=True)
            raise
    if old.get('file'):
        doc['file']=old['file']
    else:
        doc['url']=d.get('url','').strip()
        check_document_url(doc['url'])
    return put('docs',doc)

def project_data(pid):
    data={k:[r for r in rows(k) if owner(r)==pid] for k in PROJECT_KINDS}
    for account in data['accounts']: account.pop('secret',None)
    data['variables']=[qa_variables.public(r) for r in data['variables']]
    return qa_projects.preview(DATA,data)

def change_project(d,pid):
    action=d['op']
    p=next((x for x in projects(True) if x['id']==pid),None)
    if not p: raise ValueError('Dự án không tồn tại')
    if action=='restoreProject':
        if not p.get('archived'): raise ValueError('Dự án chưa được lưu trữ')
        return put('projects',dict(p,archived=False))
    others=[x for x in projects() if x['id']!=pid]
    if not others: raise ValueError('Cần giữ ít nhất một dự án đang sử dụng.')
    if action=='archiveProject':
        put('projects',dict(p,archived=True))
        return dict(next=others[0]['id'])
    data,files,preview=project_data(pid)
    if action=='projectPreview': return preview
    if d.get('confirm')!=p['name']: raise ValueError('Hãy nhập chính xác tên dự án.')
    if d.get('revision')!=preview['revision']:
        raise ValueError('Dữ liệu đã thay đổi. Hãy đóng hộp thoại và xem lại trước khi xóa.')
    event=dict(id=uid(),action='deleteProject',project=pid,name=p['name'],
               date=time.strftime('%Y-%m-%d %H:%M:%S'),counts=preview['counts'],backup='')
    if d.get('backup',True):
        event['backup']='project-'+event['id']+'.zip'
        path=DATA/event['backup']
        qa_projects.archive(DATA,path,p,data,files)
    shared=shot_files(r for r in run_summaries() if owner(r)!=pid)
    shared.update(r.get('file') for r in rows('docs') if owner(r)!=pid)
    shared.update(r.get('file') for r in rows('sources') if owner(r)!=pid)
    with closing(db()) as con,con:
        con.executemany('DELETE FROM items WHERE k=? AND id=?',
                        [(k,r['id']) for k,records in data.items() for r in records])
        con.execute("DELETE FROM items WHERE k='projects' AND id=?",(pid,))
        if pid==DEFAULT:
            con.execute("INSERT INTO items VALUES('defaultRemoved','settings','true')")
        con.execute("INSERT INTO items VALUES(?, 'audit', ?)",(event['id'],dump(event)))
        qa_telegram.prepare_data_change(DATA,pid)
    if job.get('recordProject',DEFAULT)==pid: job['steps']=[]
    failed=0
    for name in set(files)-shared:
        try: (DATA/name).unlink(missing_ok=True)
        except OSError: failed+=1
    return dict(next=others[0]['id'],backup=event['backup'],failed=failed)

def production(env):
    return bool(env.get('production') or re.search(r'(?i)(?:^|[^a-z])pro(?:d(?:uction)?)?(?:$|[^a-z])',env['name']))

def required_env(d,pid=None):
    env=get('env',d.get('env'))
    if not env: raise ValueError('Hãy chọn môi trường hợp lệ.')
    if owner(env)!=(pid if pid is not None else owner(d)):
        raise ValueError('Môi trường không thuộc dự án đang chọn.')
    return env

PRIORITIES=('Cao','Trung bình','Thấp')

def ordered_suites(pid,env):
    suites=[s for s in rows('suites') if owner(s)==pid and s['envId']==env]
    return sorted(suites,key=lambda s:s.get('order',0))

def reorder_items(d,pid,kind):
    env=required_env(d)['id']
    ids=d.get('ids')
    with closing(db()) as con,con:
        con.execute('BEGIN IMMEDIATE')
        current={row[0] for row in con.execute(
            """SELECT id FROM items WHERE k=? AND json_extract(v,'$.envId')=?
               AND coalesce(json_extract(v,'$.project'),?)=?""",(kind,env,DEFAULT,pid))}
        if (not isinstance(ids,list) or not all(isinstance(key,str) for key in ids)
                or len(ids)!=len(current) or set(ids)!=current):
            raise ValueError('Danh sách đã thay đổi. Hãy tải lại trang.')
        con.executemany("UPDATE items SET v=json_set(v,'$.order',?) WHERE k=? AND id=?",
                        [(i,kind,key) for i,key in enumerate(ids,1)])
    return {}

def prepare_run(d,pid):
    playback_options(d)
    d.pop('suiteQueue',None)
    d['files']=steps_api.attachments(d.get('files',[]))
    if 'suiteIds' not in d:
        if 'flow' in d: d['flow']=flow_settings(d['flow'],d['ids'])
        check_run(d,pid)
        return
    selected=d['suiteIds']
    if not isinstance(selected,list) or not selected or 'flow' in d:
        raise ValueError('Chọn luồng cần chạy.')
    keys=set(selected)
    queue=[s for s in ordered_suites(pid,required_env(d)['id']) if s['id'] in keys]
    if len(queue)!=len(selected) or [key for s in queue for key in s['ids']]!=d['ids']:
        raise ValueError('Luồng hoặc thứ tự đã thay đổi. Hãy tải lại danh sách trước khi chạy.')
    sharing=d.get('shareVariables') is True and len(queue)>1
    producers={}
    protected_names=set()
    for s in queue:
        try:
            needs,writes,protected=check_run(dict(d,flow=s,ids=s['ids']),pid,producers.keys(),protected_names)
            s['_needs']=needs
            s['_offers']=set()
            if sharing:
                if protected: protected_names.update(writes)
                for name in sorted(writes):
                    if name in producers:
                        raise ValueError(f"Biến {name} cũng được thu thập ở luồng {producers[name]['name']}. Hãy đổi tên để tránh ghi đè.")
                    producers[name]=s
                for name in needs:
                    producers[name]['_offers'].add(name)
        except ValueError as error:
            raise ValueError(f"{s['name']} · {error}") from error
    d['suiteQueue']=queue

def flow_settings(flow,ids):
    name=flow.get('name','').strip()
    if not name or len(name)>100: raise ValueError('Tên luồng cần từ 1 đến 100 ký tự.')
    if not isinstance(ids,list) or not ids or len(set(ids))!=len(ids):
        raise ValueError('Hãy chọn kịch bản và tránh thêm trùng.')
    return dict(name=name,stopOnError=flow.get('stopOnError') is not False)

def check_run(d,pid,available=(),protected_names=frozenset()):
    env=required_env(d,pid)
    key=env['id']
    account=get('accounts',d.get('account'))
    source=get('sources',d.get('source'))
    if d.get('account') and (account.get('env')!=key or owner(account)!=pid):
        raise ValueError('Tài khoản không thuộc môi trường đã chọn.')
    if account and not account.get('secret'):
        raise ValueError('Vào Tài khoản → Sửa và nhập lại mật khẩu sau khi khôi phục.')
    if d.get('source') and (source.get('envId')!=key or owner(source)!=pid):
        raise ValueError('Nguồn dữ liệu không thuộc môi trường đã chọn.')
    if not d.get('ids'): raise ValueError('Chọn kịch bản trước khi chạy.')
    inputs=variable_map(pid,key)
    defined=set(inputs).union(available)
    needs=set()
    writes=set()
    protected=False
    persistent=False
    for case_id in d['ids']:
        case=scoped('cases',case_id,pid)
        if case.get('envId')!=key:
            raise ValueError('Kịch bản không thuộc môi trường đã chọn.')
        if not account and any(s[0]=='Nhập' and s[2] in ('{{user}}','{{pass}}') for s in case['steps']):
            raise ValueError(f"{case['name']} cần tài khoản. Hãy chọn tài khoản thuộc môi trường đang chạy.")
        if not source and any(s[0]=='Dữ liệu' for s in case['steps']):
            raise ValueError('Hãy chọn nguồn dữ liệu của môi trường này.')
        qa_variables.check_writers(case['steps'],inputs)
        external=qa_variables.references(case['steps'],inputs_only=True)-writes
        needs.update(external.intersection(available))
        writes.update(qa_variables.captures(case['steps']))
        if not d.get('flow'): protected=False
        protected=protected or any(inputs[name]['sensitive'] for name in qa_variables.references(case['steps']).intersection(inputs))
        outputs=qa_variables.outputs(case['steps'])
        if outputs:
            persistent=True
            if protected: raise ValueError('Không lưu dữ liệu thu thập từ phiên dùng biến nhạy cảm. Chọn Chỉ lượt chạy này.')
            check_capture_names(pid,key,outputs)
        steps_api.check_inputs(case,defined if d.get('flow') else set(inputs),d.get('files',{}))
        for name in qa_variables.references(case['steps']).intersection(inputs):
            if inputs[name]['sensitive'] and not inputs[name].get('secret'):
                raise ValueError('Vào Dữ liệu kiểm thử và nhập lại giá trị nhạy cảm cho biến '+name+'.')
        for ref in steps_api.fixed_refs(case):
            steps_api.fixed_path(DATA,ref)
    if production(env) and d.get('confirmedProd')!=[key,env['url']]:
        raise ValueError('Cần xác nhận trước khi chạy trên Production. Hãy tải lại trang.')
    if needs & protected_names:
        if persistent:
            raise ValueError('Luồng nhận biến từ phiên nhạy cảm. Đổi phạm vi lưu thành Chỉ lượt chạy này trước khi chạy.')
        protected=True
    return needs,writes,protected

def export_rows(kind,pid,env_id):
    return [r for r in rows(kind) if owner(r)==pid and
            (not env_id or (r.get('envId') or 'unassigned')==env_id)]

def export_history(request):
    ids=request['ids']
    if (not isinstance(ids,list) or not ids or not all(isinstance(key,str) for key in ids)
            or len(set(ids))!=len(ids)):
        raise ValueError('Danh sách kết quả không hợp lệ.')
    records=export_rows('runs',project_id(request['project']),request['env'])
    by_id={r['id']:r for r in records}
    if any(key not in by_id for key in ids):
        raise ValueError('Lịch sử đã thay đổi. Hãy tải lại danh sách rồi xuất lại.')
    return excel('runs',[by_id[key] for key in ids])

def variable_map(pid,env):
    return {v['name']:v for v in rows('variables') if owner(v)==pid and v['envId']==env}

def preview_variables(query,pid,env):
    names=steps_api.locator_names('Thấy',query)
    records=variable_map(pid,env) if names else {}
    if any(records.get(k,{}).get('sensitive') for k in names):
        raise ValueError('Không dùng biến nhạy cảm trong Đối tượng.')
    values={k:records[k]['value'] for k in names if k in records}
    steps_api.locator_value(query,values)
    return values

def mark_data_changes(con,cases,names):
    # The revision is opaque. Never store variable values in case definitions.
    if not names: return
    affected=[(uid(),case['id']) for case in cases if names.intersection(qa_variables.references(case.get('steps',[]),inputs_only=True))]
    con.executemany("UPDATE items SET v=json_set(v,'$.dataRevision',?) WHERE k='cases' AND id=?",affected)

def check_capture_names(pid,env,names,exclude=None):
    reserved=dict.fromkeys(names,{})
    for case in export_rows('cases',pid,env):
        if case['id']==exclude: continue
        try:
            qa_variables.check_writers(case['steps'],reserved)
        except ValueError as exc:
            raise ValueError(case['name']+' · '+str(exc)) from exc

def save_captures(pid,env,values):
    existing=variable_map(pid,env)
    pending={}
    for name,(value,_) in values.items():
        old=existing.get(name,{})
        if old.get('sensitive'): raise ValueError('Không ghi đè biến nhạy cảm '+name+'.')
        item=dict(name=name,value=value,note=old.get('note',''))
        pending[name]=qa_variables.make_record(item,old,pid,env,secret)
    write_variables(existing,export_rows('cases',pid,env),pending)

def manage_variables(d,pid):
    env=required_env(d)['id']
    existing=variable_map(pid,env)
    cases=export_rows('cases',pid,env)
    old=scoped('variables',d['id'],pid) if d.get('id') else {}
    if old and old['envId']!=env: raise ValueError('Biến thuộc môi trường khác.')
    used=qa_variables.usage(cases).get((env,old.get('name')),[])
    if d['op']=='deleteVariable':
        if not old: raise ValueError('Không tìm thấy biến.')
        if used and not d.get('confirmed'):
            raise ValueError(f'Có {len(used)} kịch bản đang sử dụng biến này. Hãy xác nhận trước khi xóa.')
        with closing(db()) as con,con:
            con.execute("DELETE FROM items WHERE k='variables' AND id=?",(old['id'],))
            mark_data_changes(con,cases,{old['name']})
        return {}
    importing=d['op']=='importVariables'
    if importing:
        source=qa_variables.import_excel(base64.b64decode(d['content'],validate=True))
    else:
        source=[d]
    pending={}
    for item in source:
        name=item['name'].strip()
        if name in pending: raise ValueError('Trùng tên biến trong Excel: '+name)
        if importing:
            old=existing.get(name,{})
            if old and (not d.get('update') or old['sensitive']):
                raise ValueError('Không thể ghi đè biến '+name+'. Kiểm tra tùy chọn cập nhật và biến nhạy cảm.')
        elif used and name!=old['name']:
            raise ValueError('Không thể đổi tên biến đang được kịch bản sử dụng.')
        if name in existing and existing[name]['id']!=old.get('id'):
            raise ValueError('Tên biến đã tồn tại trong dự án và môi trường này.')
        pending[name]=qa_variables.make_record(item,old,pid,env,secret)
    if not pending: raise ValueError('Không có biến để nhập.')
    write_variables(existing,cases,pending)
    return dict(count=len(pending))

def write_variables(existing,cases,pending):
    for case in cases: qa_variables.check_writers(case.get('steps',[]),pending)
    changed={name for name,v in pending.items() if any(
        existing.get(name,{}).get(field)!=v.get(field) for field in ('sensitive','value','secret'))}
    with closing(db()) as con,con:
        con.executemany("INSERT OR REPLACE INTO items VALUES(?,'variables',?)",
                        [(v['id'],dump(v)) for v in pending.values()])
        mark_data_changes(con,cases,changed)

def api(d):
    global editor
    op=d['op']
    k=d.get('kind')
    pid=d.get('project',DEFAULT)
    if op=='state' and not any(p['id']==pid for p in projects()):
        pid=projects()[0]['id']
    project_id(pid)
    def progress():
        snapshot={k:v for k,v in job.items() if k!='result'}
        if snapshot.get('recordProject',DEFAULT)!=pid:
            snapshot['steps']=[]
            snapshot.pop('recordEnv',None)
        if snapshot.get('project',DEFAULT)!=pid:
            snapshot['message']='Đang chạy dự án khác' if snapshot['busy'] else ''
            snapshot['suiteName']=''
        return snapshot
    if op=='progress': return progress()
    if op=='runDetail':
        run=scoped('runs',d['id'],pid)
        if not run: raise ValueError('Kết quả đã bị xóa. Hãy tải lại lịch sử.')
        return {'run':run}
    if op=='state':
        state={x:rows(x) for x in 'env accounts cases docs sources bugs suites variables'.split()}
        state['runs']=run_summaries()
        state['version']=__version__
        state['telegram']=qa_telegram.public(DATA,pid)
        qa_telegram.expand_legacy_envs(state['telegram'],state['env'])
        labels={p['id']:p['name'] for p in projects(True)}
        names={e['id']:labels[owner(e)]+' · '+e['name'] for e in state['env'] if owner(e) in labels}
        state['telegram']['envLabels']=[names.get(key,'Môi trường đã xóa') for key in state['telegram']['envs']]
        state['pendingEnvironments']=environments.pending(state)
        for env in state['env']: env['production']=production(env)
        for kind in PROJECT_KINDS:
            state[kind]=[r for r in state[kind] if owner(r)==pid]
        state['variables']=qa_variables.state(state['variables'],state['cases'])
        state.update(projects=projects(),archived=[p for p in projects(True) if p.get('archived')],project=pid)
        for a in state['accounts']: a['needsPassword']=not bool(a.pop('secret',None))
        return dict(**state,timeouts=wait_settings(),policy=retention(),job=progress(),**ai_status())
    if op=='inspectStatus':
        if d['token']!=job.get('token'): raise ValueError('Phiên chọn đã kết thúc')
        return {key:job[key] for key in ('busy','message','result')}
    if op in ('editorStatus','endEditor'):
        with lock:
            active=bool(editor and editor.matches(d,pid))
            if active and op=='endEditor':
                if job['busy'] and job.get('mode') in ('pick','check'):
                    stop.set()
                    editor.close()
                else: close_editor()
                active=False
            return dict(active=active)
    if op=='stop':
        if not d.get('token') or d['token']==job.get('token'): stop.set()
        return {}
    if op in ('testAI','saveAI','forgetAI'): return configure_ai(d)
    if op=='ai': return ai(d)
    if op in ('telegramChats','testTelegram'):
        return qa_telegram.configure(DATA,pid,d,[],secret)
    with lock:
        if job['busy']: raise ValueError('Đang chạy, vui lòng đợi')
        project_id(pid)
        if op=='environmentCatalog':
            return {'items':[dict(id=e['id'],name=e['name'],project=owner(e),production=production(e))
                             for e in rows('env') if owner(e)]}
        if op=='assignEnvironment':
            target=None if k=='env' else required_env(d)
            with closing(db()) as con,con:
                environments.assign(con,k,d['id'],pid,target)
            return {}
        if op=='saveTelegram':
            return qa_telegram.configure(DATA,pid,d,{e['id']:owner(e) for e in rows('env') if owner(e)},secret,
                                         {p['id'] for p in projects(True)})
        if op=='forgetTelegram':
            qa_telegram.forget(DATA,pid)
            return {}
        if op=='restoreProject': return change_project(d,d['target'])
        if op in ('saveVariable','deleteVariable','importVariables'): return manage_variables(d,pid)
        if op in ('archiveProject','deleteProject','projectPreview'):
            result=change_project(d,pid)
            if op!='projectPreview' and editor and editor.project==pid: close_editor()
            return result
        if op=='project':
            name=d['name'].strip()
            key=pid if d.get('rename') else uid()
            if not name or len(name)>100: raise ValueError('Tên dự án cần từ 1 đến 100 ký tự')
            if any(p['name'].casefold()==name.casefold() and p['id']!=key for p in projects(True)):
                raise ValueError('Tên dự án đã tồn tại')
            return put('projects',dict(id=key,name=name))
        if op=='orderSuites': return reorder_items(d,pid,'suites')
        if op=='orderCases': return reorder_items(d,pid,'cases')
        if op in ('saveSuite','deleteSuite'):
            env=required_env(d)['id']
            old=scoped('suites',d['id'],pid) if d.get('id') else {}
            if old and old['envId']!=env: raise ValueError('Luồng thuộc môi trường khác.')
            if op=='deleteSuite':
                with closing(db()) as con,con:
                    con.execute("DELETE FROM items WHERE k='suites' AND id=?",(old['id'],))
                return {}
            value=flow_settings(d,d['ids'])
            value['priority']=d.get('priority',old.get('priority','Trung bình'))
            if value['priority'] not in PRIORITIES: raise ValueError('Mức ưu tiên không hợp lệ.')
            for key in d['ids']:
                if scoped('cases',key,pid).get('envId')!=env:
                    raise ValueError('Kịch bản thuộc môi trường khác.')
            if any(owner(x)==pid and x['envId']==env and x['id']!=old.get('id') and
                   x['name'].casefold()==value['name'].casefold() for x in rows('suites')):
                raise ValueError('Tên luồng đã tồn tại trong môi trường này.')
            value.update(id=old.get('id') or uid(),project=pid,envId=env,ids=d['ids'])
            # Before suite IDs were recorded, history was linked by environment and name.
            value['legacyName']=old.get('legacyName',old.get('name',''))
            if not old:
                value['order']=1+max((s.get('order',0) for s in ordered_suites(pid,env)),default=0)
                return put('suites',value)
            # Keep the original row order of suites created before drag sorting.
            if 'order' in old: value['order']=old['order']
            with closing(db()) as con,con:
                con.execute("UPDATE items SET v=? WHERE k='suites' AND id=?",(dump(value),value['id']))
            return value
        if op=='moveCase': return move_case(d['id'],pid,d['destination'],d.get('env'))
        if op=='assignSource':
            source=scoped('sources',d['id'],pid)
            source['envId']=required_env(d)['id']
            return put('sources',source)
        if op=='clearRuns': return clear_runs(d)
        if op=='timeouts':
            return put('settings',dict(id='timeouts',**{k:seconds(d[k]) for k in ('element','load','url')}))
        if op=='policy':
            if d['days'] not in (7,30,60,90) or d['photos'] not in (7,30,60,90) or d['photos']>d['days']:
                raise ValueError('Thời gian lưu ảnh phải ngắn hơn hoặc bằng thời gian lưu kết quả.')
            return put('settings',dict(id='retention',auto=d['auto'] is True,days=d['days'],photos=d['photos']))
        if op in ('record','run','pick','check'):
            inspecting=op in ('pick','check')
            env=required_env(d)
            if op=='record' and production(env) and d.get('confirmedProd')!=[env['id'],env['url']]:
                raise ValueError('Hãy xác nhận ghi trên Production.')
            if op=='check':
                d['locatorVariables']=preview_variables(d['query'],pid,env['id'])
            if op=='run':
                prepare_run(d,pid)
            job['project']=pid
            if op=='record':
                job['recordProject']=pid
                job['recordEnv']=d['env']
            stop.clear()
            job.update(busy=True,message='Đang mở Chrome…',mode=op,result=None,token=uid(),
                       skipped=0,suiteNumber=0,suiteTotal=0,suiteName='',
                       current=0,total=len(d['ids']) if op=='run' else 0,completed=0,step=0,stepCount=0)
            if op=='record': job['steps']=[]
            if inspecting:
                if editor and editor.matches(d,pid) and editor.env==env:
                    editor.requests.put(d)
                else:
                    close_editor()
                    editor=EditorBrowser(env,pid)
                    threading.Thread(target=editor.serve,args=(d,),daemon=True).start()
                return dict(token=job['token'],editorKey=editor.key)
            threading.Thread(target=worker,args=(d,),daemon=True).start()
            return {'token':job['token']}
        if k not in ('env','accounts','cases','docs','sources','bugs'): raise ValueError('Sai nhóm')
        old=scoped(k,d['id'],pid) if d.get('id') else {}
        if k=='docs' and op in ('save','upload'): return save_document(d,pid,old)
        if op=='delete' and old:
            if k=='env' and any(x.get('envId')==old['id'] for group in ('cases','sources','suites','variables') for x in rows(group)):
                raise ValueError('Môi trường còn kịch bản, luồng hoặc dữ liệu kiểm thử.')
            if k=='env' and any(a['env']==old['id'] for a in rows('accounts')): raise ValueError('Môi trường còn tài khoản')
            with closing(db()) as con,con: con.execute('DELETE FROM items WHERE id=?',(old['id'],))
            if k=='env' and editor and editor.env['id']==old['id']: close_editor()
            if k=='cases':
                for ref in steps_api.fixed_refs(old): (DATA/ref).unlink(missing_ok=True)
            if old.get('file') and not any(r.get('file')==old['file'] for r in rows(k)):
                (DATA/old['file']).unlink(missing_ok=True)
            return {}
        if op=='upload':
            if k in ('cases','sources'): env_id=required_env(d)['id']
            raw=base64.b64decode(d['content'])
            ext=Path(d['name']).suffix.lower()
            if k=='sources' and ext=='.xlsx':
                openpyxl.load_workbook(io.BytesIO(raw),read_only=True).close()
                file=uid()+ext
                (DATA/file).write_bytes(raw)
                put(k,dict(project=pid,name=d['name'],file=file,envId=env_id))
            elif k=='cases' and ext=='.xlsx':
                groups={}
                notes={}
                book=openpyxl.load_workbook(io.BytesIO(raw),read_only=True,data_only=True)
                columns=6 if book.active.cell(1,6).value=='Phạm vi lưu' else 5
                for row in book.active.iter_rows(min_row=2,max_col=columns,values_only=True):
                    if all(x is None for x in row): continue
                    name,*s=['' if x is None else str(x) for x in row]
                    while len(s)>3 and not s[-1]: s.pop()
                    if not name.strip(): raise ValueError('Thiếu tên kịch bản')
                    steps=groups.setdefault(name,[])
                    if s[0]=='Ghi chú':
                        if any(s[2:]): raise ValueError('Dòng Ghi chú chỉ nhập nội dung ở cột Đối tượng.')
                        notes.setdefault(name,[]).append(dict(at=len(steps),text=s[1]))
                    else:
                        steps.append(s)
                if not groups: raise ValueError('Tệp trống')
                inputs=variable_map(pid,env_id)
                for name,steps in groups.items():
                    qa_variables.check_writers(validate(steps),inputs)
                    steps_api.validate_notes(notes.get(name,[]),len(steps))
                for name,steps in groups.items():
                    put(k,dict(project=pid,envId=env_id,name=name,steps=steps,notes=notes.get(name,[])))
            else: raise ValueError('Sai định dạng tệp')
            return {}
        if op!='save': raise ValueError('Yêu cầu không hợp lệ')
        v={'name':d['name'].strip(),'id':old.get('id',uid())}
        if not v['name']: raise ValueError('Thiếu tên')
        if k in PROJECT_KINDS: v['project']=pid
        if k=='cases':
            v['envId']=required_env(d)['id']
            if old.get('envId')==v['envId'] and 'order' in old: v['order']=old['order']
            if old.get('dataRevision'): v['dataRevision']=old['dataRevision']
            v['steps']=validate(d['steps'])
            v['notes']=steps_api.validate_notes(d.get('notes',old.get('notes',[])),len(v['steps']))
            qa_variables.check_writers(v['steps'],variable_map(pid,v['envId']))
            outputs=qa_variables.outputs(v['steps'])
            if outputs: check_capture_names(pid,v['envId'],outputs,v['id'])
            steps_api.save_case_files(DATA,v,old,d.get('fixedFiles',{}),put)
            return {'id':v['id']}
        elif k=='env':
            origin(d['url'])
            if old and origin(old['url'])!=origin(d['url']) and any(v['envId']==old['id'] for v in rows('variables')):
                raise ValueError('Môi trường có biến kiểm thử. Tạo môi trường mới cho địa chỉ này.')
            if old and origin(old['url'])!=origin(d['url']) and any(
                    case.get('envId')==old['id'] and case.get('fixedFiles') for case in rows('cases')):
                raise ValueError('Môi trường có kịch bản dùng tệp cố định. Hãy tạo môi trường mới cho địa chỉ này.')
            if old and origin(old['url'])!=origin(d['url']) and any(a['env']==old['id'] for a in rows('accounts')): raise ValueError('Tạo môi trường mới cho địa chỉ này')
            v['url']=d['url']
            v['production']=bool(d.get('production'))
            v['sso']=trusted_sso(d.get('sso',old.get('sso','')))
            if v['sso'] and v['sso']!=old.get('sso') and d.get('confirmSSO')!=v['sso']:
                raise ValueError('Hãy xác nhận địa chỉ đăng nhập SSO trước khi lưu.')
        elif k=='accounts':
            required_env(d)
            if not d['password'] and (old.get('env')!=d['env'] or not old.get('secret')): raise ValueError('Nhập mật khẩu')
            v.update(user=d['user'],role=d['role'],rights=d['rights'],env=d['env'],secret=secret(d['password']) if d['password'] else old['secret'])
        elif k=='bugs':
            if d['run']: scoped('runs',d['run'],pid)
            v.update(run=d['run'],detail=d['detail'],status=d['status'])
        else: raise ValueError('Sai nhóm')
        put(k,v)
        if k=='env' and editor and editor.env['id']==v['id']: close_editor()
        return {'id':v['id']}

transfer=qa_backup.Transfer()
def backup_request(action,raw=b'',token=''):
    checks=(validate,origin,trusted_sso,check_document_url)
    with lock:
        if job['busy']: raise ValueError('Hãy đợi công cụ chạy xong trước khi sao lưu hoặc khôi phục.')
        with closing(db()) as con:
            if action=='export': return qa_backup.build(con,DATA,checks)
            if action=='preview': return transfer.preview(raw,checks)
            if action!='restore': raise ValueError('Thao tác không hợp lệ.')
            result=transfer.restore(raw,token,con,DATA,checks,
                                    before_commit=lambda: qa_telegram.prepare_data_change(DATA))
            close_editor()
            job.clear()
            job.update(busy=False,steps=[],message='')
            return result

WEB_ASSETS={
    '/updates.js':'text/javascript;charset=utf-8',
    '/studio.js':'text/javascript;charset=utf-8',
    '/telegram.js':'text/javascript;charset=utf-8',
    '/studio.css':'text/css;charset=utf-8',
    '/locator-risk.js':'text/javascript;charset=utf-8',
    '/qa-studio.svg':'image/svg+xml',
    '/inter-latin-600.woff2':'font/woff2',
}

trial = '--trial' in sys.argv
def switching_version():
    return trial and (updates.WORK/'pending.json').exists()


class Handler(BaseHTTPRequestHandler):
    updating = False

    def update_request(self,size):
        action = self.path.split('/')[-1]
        if DATA!=ROOT/'data' or __name__!='__main__':
            return self.send(b'{}',status=404)
        if action in ('auto','check','on','off','status'):
            return self.send(dump(updates.status(action)).encode())
        if action!='install' or not 0<=size<=updates.LIMIT:
            raise ValueError('Gói ZIP không hợp lệ hoặc vượt 32 MB.')
        tab=self.headers.get('X-Studio-Tab','')
        def ready():
            if self.updating or job['busy'] or (editor and not editor.closed) or qa_telegram.pending():
                raise ValueError('Hãy đợi tác vụ hoàn tất và kết thúc phiên Chrome trước khi cập nhật.')
            if self.tabs.other_tabs(tab):
                raise ValueError('Hãy lưu thay đổi và đóng các tab QA Studio khác trước khi cập nhật.')
        with lock:
            ready()
        raw=self.rfile.read(size)
        with updates.mutex:
            task,target,digest=updates.prepare(raw,self.headers.get('X-Release',''))
            with lock:
                ready()
                marker=updates.WORK/'active'
                marker.touch(exist_ok=False)
                try:
                    updates.launch(task,target,digest)
                except Exception:
                    marker.unlink()
                    raise
                Handler.updating=True
                self.send(dump(dict(target=target)).encode())
                self.server.shutdown()

    tabs=BrowserTabs()

    def send(self,b,mime='application/json',download='',status=200):
        self.send_response(status)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(b)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('X-Frame-Options','DENY')
        if download: self.send_header('Content-Disposition',"attachment; filename*=UTF-8''"+quote(download,safe=''))
        try:
            self.end_headers()
            self.wfile.write(b)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            # The browser can cancel a pending response during navigation.
            self.close_connection=True
    def do_GET(self):
        if self.headers.get('Host')!=HOST: return self.send_error(403)
        if self.path=='/launcher/health':
            if switching_version():
                from launcher.worker import check_db
                check_db(DATA/'qa.db')
                for asset in WEB_ASSETS:
                    if not (WEB/asset[1:]).is_file(): return self.send_error(503)
            return self.send(f"{os.environ.get('QA_TRIAL_ID','')}:{__version__}".encode(),'text/plain')
        if switching_version() or self.updating: return self.send_error(503)
        if self.path=='/launcher/status': return self.send(INSTANCE.encode(),'text/plain')
        if self.path in ('/','/demo'): return self.send((WEB/('index.html' if self.path=='/' else 'demo.html')).read_bytes(),'text/html;charset=utf-8')
        if self.path in WEB_ASSETS:
            return self.send((WEB/self.path[1:]).read_bytes(),WEB_ASSETS[self.path])
        name=self.path[1:]
        filename,_,query=name.partition('?')
        if filename in ('variables.xlsx','variables-sample.xlsx'):
            params=parse_qs(query)
            pid=params.get('project',[DEFAULT])[0]
            env=params.get('env',[''])[0]
            if filename=='variables-sample.xlsx':
                records=[dict(name='ma_phan_anh',value='PA001',note='Mã để tìm kiếm',sensitive=False)]
            else:
                if get('env',env).get('project')!=pid or not any(p['id']==pid for p in projects()): return self.send_error(404)
                records=variable_map(pid,env).values()
            return self.send(qa_variables.export_excel(records),'application/octet-stream',filename)
        if filename in ('cases.xlsx','runs.xlsx'):
            params=parse_qs(query)
            records=export_rows(filename[:-5],params.get('project',[DEFAULT])[0],params.get('env',[''])[0])
            return self.send(excel(filename[:-5],records),'application/octet-stream',filename)
        if name in ('sample.xlsx','sources.xlsx'): return self.send(excel(name[:-5]),'application/octet-stream',name)
        if filename=='document':
            params=parse_qs(query)
            doc=get('docs',params.get('id',[''])[0])
            pid=params.get('project',[''])[0]
            file=doc.get('file','')
            if (owner(doc)!=pid or not any(p['id']==pid for p in projects())
                    or not DOCUMENT_FILE.fullmatch(file)
                    or not (DATA/file).is_file() or (DATA/file).is_symlink()):
                return self.send_error(404)
            title=re.sub(r'\.(pdf|docx?)$','',doc['name'],flags=re.I)
            download=re.sub(r'[\\/:*?"<>|\x00-\x1f]','_',title)+Path(file).suffix
            return self.send((DATA/file).read_bytes(),'application/octet-stream',download)
        if filename=='source':
            params=parse_qs(query)
            pid=params.get('project',[''])[0]
            item=get('sources',params.get('id',[''])[0])
            file=item.get('file','')
            if (not item or owner(item)!=pid or not any(p['id']==pid for p in projects())
                    or not re.fullmatch(r'[a-f0-9]{32}\.xlsx',file) or (DATA/file).is_symlink()
                    or not (DATA/file).is_file()): return self.send_error(404)
            return self.send((DATA/file).read_bytes(),'application/octet-stream',file)
        if re.fullmatch(r'[0-9a-f]{32}\.png',filename):
            pid=parse_qs(query).get('project',[''])[0]
            path=DATA/filename
            if (any(p['id']==pid for p in projects()) and path.is_file() and not path.is_symlink()
                    and filename in shot_files(r for r in run_summaries() if owner(r)==pid)):
                return self.send(path.read_bytes(),'image/png')
        self.send_error(404)
    def do_POST(self):
        if self.headers.get('Origin')!=URL or self.headers.get('Host')!=HOST: return self.send_error(403)
        if switching_version() or self.updating: return self.send_error(503)
        if self.path=='/launcher/open':
            return self.send(b'',status=200 if self.tabs.reserve() else 204)
        tab=re.fullmatch(r'/launcher/(tab|leave)/([a-f0-9-]{36})',self.path)
        if tab:
            focus=self.tabs.update(tab[2],closed=tab[1]=='leave')
            return self.send(dump(dict(focus=focus)).encode())
        if self.path=='/launcher/stop':
            with lock:
                if job['busy']:
                    activity={'record':'ghi thao tác','pick':'chọn phần tử','check':'kiểm tra phần tử'}.get(job.get('mode'),'chạy kiểm thử')
                    return self.send(dump({'error':f'Đang {activity}. Hãy đợi hoàn tất hoặc bấm Dừng trước khi thoát.'}).encode(),status=409)
                if editor and not editor.closed:
                    return self.send(dump({'error':'Hãy vào Kịch bản kiểm thử và bấm Kết thúc phiên trước khi thoát.'}).encode(),status=409)
                if qa_telegram.pending():
                    return self.send(dump({'error':'Đang gửi báo cáo Telegram. Hãy đợi gửi xong rồi bấm Thoát lại.'}).encode(),status=409)
                self.send(b'{}')
                self.server.shutdown()
            return
        try:
            size=int(self.headers['Content-Length'])
            if self.path.startswith('/update/'):
                try:
                    return self.update_request(size)
                except (ValueError,zipfile.BadZipFile,requests.RequestException,OSError,KeyError,RuntimeError) as err:
                    msg=str(err) if isinstance(err,ValueError) else 'Không thể tải hoặc xác minh bản cập nhật. Bản đang dùng vẫn được giữ nguyên.'
                    return self.send(dump(dict(error=msg)).encode(),status=400)
            if self.path in ('/backup/export','/backup/preview','/backup/restore'):
                if not 0<=size<=qa_backup.LIMIT: raise ValueError('Tệp vượt 256 MB.')
                res=backup_request(self.path.split('/')[-1],self.rfile.read(size),self.headers.get('X-Preview',''))
                if isinstance(res,bytes):
                    return self.send(res,'application/zip',time.strftime('QA_Backup_%Y%m%d_%H%M%S.zip'))
            elif self.path=='/runs.xlsx':
                if not 0<size<=30000000: raise ValueError('Danh sách quá lớn.')
                content=export_history(json.loads(self.rfile.read(size)))
                return self.send(content,'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet','runs.xlsx')
            elif self.path=='/api':
                if not 0<size<=30000000: raise ValueError('Tệp quá lớn')
                res=api(json.loads(self.rfile.read(size)))
            else: return self.send_error(404)
        except (zipfile.BadZipFile,KeyError,TypeError,AttributeError,json.JSONDecodeError):
            res={'error':'Tệp hoặc dữ liệu không hợp lệ. Kiểm tra lại bản sao QA Studio.'}
        except Exception as e: res={'error':str(e)}
        self.send(dump(res).encode())
if __name__=='__main__':
    class StudioServer(ThreadingHTTPServer):
        allow_reuse_address=False

    if (updates.WORK/'pending.json').exists() and not trial:
        sys.exit('Hãy mở QA Studio.bat để khôi phục phiên cập nhật.')
    host,port=HOST.split(':')
    server=StudioServer((host,int(port)),Handler)
    if trial:
        # If the updater itself crashes, leave the journal for BAT recovery.
        def trial_timeout():
            time.sleep(75)
            if switching_version():
                os._exit(1)
        threading.Thread(target=trial_timeout,daemon=True).start()
    environments.upgrade(DATA)
    if not rows('env') and not rows('cases') and not rows('projects'):
        demo=put('env',dict(name='Thử nghiệm nội bộ',url=URL+'/demo'))
        put('cases',dict(envId=demo['id'],name='Tạo đơn hàng mẫu',steps=[['Nhập','label=Khách hàng','Minh Anh'],['Bấm','Tạo đơn',''],['Thấy','Đã tạo đơn cho Minh Anh','']]))
    threading.Thread(target=cleanup_loop,daemon=True).start()
    if '--background' not in sys.argv: webbrowser.open(URL)
    with server:
        server.serve_forever()
