import base64, ctypes as c, io, json, os, sqlite3, threading, time, uuid, webbrowser
from pathlib import Path
import re, zipfile, hashlib
from urllib.parse import urljoin, urlsplit, parse_qs
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from contextlib import closing
import openpyxl, requests
import qa_backup
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parent
WEB=ROOT/'web'
DATA=ROOT/'data'
DATA.mkdir(exist_ok=True)
HOST='127.0.0.1:8765'
URL='http://'+HOST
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

def move_case(key,pid,destination):
    scoped('cases',key,pid)
    project_id(destination)
    with closing(db()) as con,con:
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
               FROM items r LEFT JOIN items c ON c.k='cases' AND c.id=json_extract(r.v,'$.case')
               WHERE r.k='runs' ORDER BY r.rowid DESC""")]
def put(k,v):
    v.setdefault('id',uid())
    with closing(db()) as con,con:
        con.execute('INSERT OR REPLACE INTO items VALUES(?,?,?)',(v['id'],k,dump(v)))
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
         'Chờ cố định','Chờ hiển thị','Chờ biến mất','Chờ tải trang','Chờ chuyển trang','Chờ có thể bấm']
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
    if len(step)==4 and step[3]!='': return seconds(step[3])
    return settings['load' if a in ('Mở','Chờ tải trang') else 'url' if a=='Chờ chuyển trang' else 'element']

def validate(steps):
    if not isinstance(steps,list) or not 1<=len(steps)<=200: raise ValueError('Cần 1–200 bước')
    for s in steps:
        if not isinstance(s,list) or len(s) not in (3,4) or not all(isinstance(x,str) for x in s) or s[0] not in actions:
            raise ValueError('Bước không hợp lệ '+str(s))
        if s[0] not in ('Chờ cố định','Chờ tải trang') and not s[1].strip():
            raise ValueError('Thiếu đối tượng cho bước '+s[0])
        if len(s)==4 and s[3]: seconds(s[3])
        if s[0]=='Chờ cố định': seconds(s[2])
    return steps
def origin(url):
    u=urlsplit(url)
    if u.scheme not in ('http','https') or not u.hostname or u.username: raise ValueError('URL không hợp lệ')
    return u.scheme,u.hostname,u.port if u.port is not None else (443 if u.scheme=='https' else 80)

def login_origin(url):
    scheme,host,port=origin(url)
    if ':' in host: host='['+host+']'
    return f'{scheme}://{host}'+('' if port==(443 if scheme=='https' else 80) else f':{port}')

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
        field.fill(value)
    finally:
        field.dispose()
def target(page,q):
    if q.startswith(('xpath=','//','(//','/html/')): return page.locator(q if q.startswith('xpath=') else 'xpath='+q)
    if q.startswith('role='):
        role,_,name=q[5:].partition('|')
        return page.get_by_role(role,name=name,exact=True)
    if q.startswith('css='): return page.locator(q)
    if q.startswith('label='): return page.get_by_label(q[6:],exact=True)
    if q.startswith('hint='): return page.get_by_placeholder(q[5:],exact=True)
    return page.get_by_text(q,exact=True)
def read_source(source,key):
    if not source: raise ValueError('Chưa chọn nguồn dữ liệu')
    book=openpyxl.load_workbook(DATA/source['file'],read_only=True,data_only=True)
    try:
        for r in book.active.iter_rows(min_row=2,values_only=True):
            if len(r)>=2 and str(r[0])==key:
                return str(r[1])
        raise ValueError('Không có khóa '+key)
    finally: book.close()
def playback_options(data):
    if data.get('hidden') or not data.get('watch'): return (0,0)
    delay,hold=data.get('delay',2),data.get('hold',15)
    if delay not in (0.5,1,2,3,5,10) or hold not in (0,5,10,15,30,60,120,300):
        raise ValueError('Thời gian xem chậm không hợp lệ')
    return delay,hold

def run_case(browser,case,config,playback=(0,0)):
    delay,hold=playback
    paused=0
    env,acc,source=config
    ctx=browser.new_context()
    page=ctx.new_page()
    settings=wait_settings()
    page.set_default_timeout(settings['load']*1000)
    t=time.monotonic()
    result=dict(name=case['name'],case=case['id'],env=env['name'],account=acc.get('name',''),date=time.strftime('%Y-%m-%d %H:%M:%S'),status='Đạt',error='',shot='',steps=case['steps'])
    pwd=secret(acc['secret'],True) if acc.get('secret') else ''
    result.update(project=owner(case),envId=env['id'],accountId=acc.get('id',''),sourceId=source.get('id',''))
    expected={'Thấy':'Hiển thị','Bấm':'Bấm được','Mở':'Mở được trang','Chọn':'Chọn được mục',
              'Nhập':'Điền được ô','Phím':'Gửi được phím'}
    expected.update({'Chờ hiển thị':'Hiển thị','Chờ biến mất':'Ẩn hoặc không còn trên trang',
                     'Chờ tải trang':'Trang tải xong','Chờ chuyển trang':'URL khớp mẫu','Chờ có thể bấm':'Có thể bấm'})
    metrics=result['metrics']=[dict(status='Chưa chạy',ms=None,timeout=timeout_for(s,settings),
        expected=expected.get(s[0],s[2]),actual='') for s in case['steps']]
    def clean(value):
        return (value.replace(pwd,'***') if pwd else value)[:500]
    n=0
    try:
        page.goto(env['url'],wait_until='domcontentloaded')
        for n,step in enumerate(case['steps'],1):
            job.update(step=n,stepCount=len(case['steps']))
            a,q,v=step[:3]
            if delay:
                job['message']=f"{case['name']} · Sắp chạy bước {n} · {a}"
                before=time.monotonic()
                page.wait_for_timeout(delay*1000)
                paused+=time.monotonic()-before
            metric=metrics[n-1]
            started=time.monotonic()
            try:
                job['message']=f"{case['name']} · Bước {n} · {a}"
                if metric['timeout']:
                    page.set_default_timeout(metric['timeout']*1000)
                    job['message']+=f" · {metric['timeout']} giây"
                if a=='Chờ cố định':
                    page.wait_for_timeout(metric['timeout']*1000)
                    continue
                if a=='Chờ tải trang':
                    page.wait_for_load_state('load')
                    continue
                if a=='Chờ chuyển trang':
                    page.wait_for_url(q.strip(),wait_until='commit')
                    continue
                if a=='Mở':
                    url=urljoin(env['url'],q)
                    if origin(url)!=origin(env['url']): raise ValueError('Khác môi trường')
                    page.goto(url,wait_until='domcontentloaded')
                    continue
                if a=='Dữ liệu':
                    actual=read_source(source,q)
                    metric['actual']=clean(actual)
                    if actual!=v: raise ValueError(f'{q} dự kiến {v}, thực tế {actual}')
                    continue
                loc=target(page,q)
                if a=='Bấm': loc.click()
                elif a=='Nhập':
                    if v in ('{{user}}','{{pass}}'):
                        loc.wait_for()
                        if not acc: raise ValueError('Chưa chọn tài khoản cho môi trường này')
                        fill_account(loc,env,pwd if v=='{{pass}}' else acc['user'])
                    else: loc.fill(v)
                elif a=='Chọn': loc.select_option(value=v)
                elif a=='Phím': loc.press(v)
                elif a in ('Thấy','Chờ hiển thị'): loc.wait_for()
                elif a=='Chờ biến mất': loc.wait_for(state='hidden')
                elif a=='Chờ có thể bấm': loc.click(trial=True)
                elif a=='Bằng':
                    loc.wait_for()
                    actual=loc.evaluate("e=>e.type==='password'?null:('value' in e?e.value:e.innerText.trim())")
                    if actual is None: raise ValueError('Không đọc giá trị trường mật khẩu')
                    metric['actual']=clean(actual)
                    if actual!=v: raise ValueError(f'Dự kiến {v}, thực tế {actual}')
            except Exception:
                metric['status']='Lỗi'
                raise
            finally:
                metric['ms']=round((time.monotonic()-started)*1000)
                if metric['status']!='Lỗi':
                    metric['status']='Đạt'
                    if a not in ('Bằng','Dữ liệu'): metric['actual']=metric['expected']
    except Exception as e:
        raw=str(e)
        msg=(raw.replace(pwd,'***') if pwd else raw)[:4000]
        if n:
            if 'strict mode violation' in msg:
                metric.update(expected='Khớp đúng 1 đối tượng',actual='Khớp nhiều đối tượng')
            elif 'Timeout' in msg:
                metric['actual']='Quá thời gian chờ'
            elif not metric['actual'] and not msg.startswith('Dự kiến '):
                metric['actual']='Không hoàn tất'
        result.update(failedStep=n,status='Lỗi',error=f'Bước {n} · '+msg)
        try:
            shot=uid()+'.png'
            page.screenshot(path=DATA/shot,mask=[page.locator('input[type=password]')],timeout=4000)
            result['shot']=shot
        except Exception: pass
    finally:
        result['seconds']=round(time.monotonic()-t-paused,2)
        put('runs',result)
        if hold and not stop.is_set():
            job['message']=f"{case['name']} · {result['status']} · Giữ Chrome {hold} giây"
            stop.wait(hold)
        ctx.close()

def inspect_page(page,env,data):
    page.set_default_timeout(wait_settings()['load']*1000)
    picking=data['op']=='pick'
    if picking: page.add_init_script(path=WEB/'picker.js')
    page.goto(env['url'],wait_until='domcontentloaded')
    if not picking:
        loc=target(page,data['query'])
        for _ in range(30):
            if stop.is_set() or loc.count(): break
            page.wait_for_timeout(200)
        count=loc.count()
        visible=count==1 and loc.is_visible()
        return dict(count=count,visible=visible)
    job['message']='Chọn đối tượng trên Chrome · F2 để bật hoặc tắt chế độ chọn'
    until=time.monotonic()+300
    while not stop.is_set() and not page.is_closed() and time.monotonic()<until:
        page.wait_for_timeout(150)
        try:
            if not page.evaluate('!!window.__qaSelected'): continue
            element=page.evaluate_handle('window.__qaSelected')
            candidates=element.evaluate('(e)=>window.__qaCandidates(e)')
        except Exception:
            if page.is_closed(): break
            continue
        result=[]
        for query in candidates[:12]:
            try:
                loc=target(page,query)
                if loc.count()==1 and loc.evaluate('(node, e)=>node===e',element,timeout=800):
                    result.append(query)
            except Exception: continue
        if not result: raise ValueError('Không xác định được đối tượng duy nhất. Vui lòng chọn lại.')
        return dict(options=result)
    raise ValueError('Đã hủy hoặc hết thời gian chọn.')

def worker(data):
    try:
        env=get('env',data['env'])
        if not env: raise ValueError('Hãy chọn môi trường')
        acc=get('accounts',data.get('account'))
        if acc and acc['env']!=env['id']: raise ValueError('Sai môi trường tài khoản')
        config=env,acc,get('sources',data.get('source'))
        with sync_playwright() as p:
            browser=p.chromium.launch(channel='chrome',headless=data.get('hidden',False))
            if data['op'] in ('pick','check'):
                job['result']=inspect_page(browser.new_page(),env,data)
            elif data['op']=='record':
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
            else:
                for number,i in enumerate(data['ids'],1):
                    if stop.is_set(): break
                    case=get('cases',i)
                    job.update(current=number,step=0,stepCount=0,message='Đang mở trang')
                    if case: run_case(browser,case,config,playback_options(data))
                    job['completed']=number
            browser.close()
        job['message']='Đã dừng' if stop.is_set() else 'Hoàn tất'
    except Exception as e: job['message']=str(e)[:500]
    finally: job['busy']=False

def excel(kind, records=None):
    b=openpyxl.Workbook()
    w=b.active
    if kind=='runs':
        w.append(['Ngày','Kịch bản','Môi trường','Tài khoản','Kết quả','Giây','Chi tiết','Ảnh'])
        for r in (rows(kind) if records is None else records): w.append([r[k] for k in 'date name env account status seconds error shot'.split()])
    elif kind=='sources':
        w.append(['Khóa','Giá trị'])
        w.append(['DH01','Đã thanh toán'])
    else:
        w.append(['Kịch bản','Thao tác','Đối tượng','Giá trị','Timeout (giây)'])
        for r in (rows('cases') if records is None else records) if kind=='cases' else [dict(name='Tìm kiếm',steps=[['Nhập','hint=Tìm kiếm','Hà Nội'],['Bấm','Tìm',''],['Thấy','Hà Nội','']])]:
            for s in r['steps']: w.append([r['name'],*s])
    for row in w:
        for cell in row:
            if isinstance(cell.value,str): cell.data_type='s'
    for col in 'ABCDEFGH': w.column_dimensions[col].width=34
    w.freeze_panes='A2'
    out=io.BytesIO()
    b.save(out)
    return out.getvalue()
def ai(d):
    if not os.getenv('OPENAI_API_KEY'): raise ValueError('Chưa cấu hình OPENAI_API_KEY')
    prompt="""Viết kịch bản QA. Trả duy nhất JSON {"steps":[["Bấm","Lưu","",""]]}.
Mỗi bước 4 chuỗi: hành động, đối tượng, giá trị, timeout (trống hoặc 1-300 giây). Giữ timeout cũ nếu không yêu cầu đổi. Hành động hợp lệ Mở (đường dẫn), Bấm, Nhập, Chọn (value), Thấy, Bằng, Dữ liệu (khóa Excel), Phím, Chờ biến mất, Chờ có thể bấm, Chờ chuyển trang (đối tượng là URL hoặc mẫu **/home**), Chờ tải trang (không đối tượng), Chờ cố định (không đối tượng, giá trị là số giây 1-300).
Đối tượng là chữ chính xác hoặc label=nhãn, hint=placeholder, css=selector. Dùng {{user}}, {{pass}} cho đăng nhập. Sửa theo mô tả nếu có bước cũ."""
    r=requests.post('https://api.openai.com/v1/chat/completions',headers={'Authorization':'Bearer '+os.environ['OPENAI_API_KEY']},json=dict(model=os.getenv('QA_MODEL','gpt-4o-mini'),response_format={'type':'json_object'},messages=[dict(role='system',content=prompt),dict(role='user',content=d['prompt'])]),timeout=60)
    r.raise_for_status()
    return validate(json.loads(r.json()['choices'][0]['message']['content'])['steps'])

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
               ids=sorted(ids),photos=[r['shot'] for r in photos],backup='')
    if d.get('backup'):
        event['backup']='runs-'+event['id']+'.xlsx'
        (DATA/event['backup']).write_bytes(excel('runs',targets))
    with closing(db()) as con,con:
        con.executemany("DELETE FROM items WHERE k='runs' AND id=?",[(i,) for i in ids])
        for r in photos:
            if r['id'] not in ids:
                con.execute("UPDATE items SET v=? WHERE k='runs' AND id=?",(dump(dict(r,shot='')),r['id']))
        con.execute("INSERT INTO items VALUES(?, 'audit', ?)",(event['id'],dump(event)))
    failed=0
    for name in event['photos']:
        try: (DATA/name).unlink(missing_ok=True)
        except OSError: failed+=1
    return dict(count=len(ids),failed=failed,backup=event['backup'])

def cleanup_loop():
    while True:
        try:
            with lock:
                if not job['busy']: clear_runs({},True)
        except Exception as e: print('Lỗi dọn lịch sử',e)
        time.sleep(3600)

def project_data(pid):
    data={k:[r for r in rows(k) if owner(r)==pid] for k in ('cases','runs','bugs')}
    names={r['shot'] for r in data['runs'] if r.get('shot')}
    if any(not re.fullmatch(r'[0-9a-f]{32}\.png',n) or (DATA/n).is_symlink() for n in names):
        raise ValueError('Tên tệp ảnh không hợp lệ')
    photos=sorted(n for n in names if (DATA/n).is_file())
    counts={k:len(v) for k,v in data.items()}
    counts.update(photos=len(photos),missing=len(names)-len(photos))
    revision=hashlib.sha256(dump([data,photos]).encode()).hexdigest()
    return data,photos,dict(counts=counts,revision=revision)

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
    data,photos,preview=project_data(pid)
    if action=='projectPreview': return preview
    if d.get('confirm')!=p['name']: raise ValueError('Hãy nhập chính xác tên dự án.')
    if d.get('revision')!=preview['revision']:
        raise ValueError('Dữ liệu đã thay đổi. Hãy đóng hộp thoại và xem lại trước khi xóa.')
    event=dict(id=uid(),action='deleteProject',project=pid,name=p['name'],
               date=time.strftime('%Y-%m-%d %H:%M:%S'),counts=preview['counts'],backup='')
    if d.get('backup',True):
        event['backup']='project-'+event['id']+'.zip'
        path=DATA/event['backup']
        with zipfile.ZipFile(path,'x',zipfile.ZIP_DEFLATED) as z:
            z.writestr('project.json',dump(dict(project=p,**data)))
            for name in photos: z.write(DATA/name,'images/'+name)
        with zipfile.ZipFile(path) as z:
            if z.testzip(): raise ValueError('Sao lưu bị lỗi. Chưa xóa dữ liệu.')
    shared={r.get('shot') for r in run_summaries() if owner(r)!=pid}
    with closing(db()) as con,con:
        con.executemany('DELETE FROM items WHERE k=? AND id=?',
                        [(k,r['id']) for k,records in data.items() for r in records])
        con.execute("DELETE FROM items WHERE k='projects' AND id=?",(pid,))
        if pid==DEFAULT:
            con.execute("INSERT INTO items VALUES('defaultRemoved','settings','true')")
        con.execute("INSERT INTO items VALUES(?, 'audit', ?)",(event['id'],dump(event)))
    if job.get('recordProject',DEFAULT)==pid: job['steps']=[]
    failed=0
    for name in set(photos)-shared:
        try: (DATA/name).unlink(missing_ok=True)
        except OSError: failed+=1
    return dict(next=others[0]['id'],backup=event['backup'],failed=failed)

def production(env):
    return bool(env.get('production') or re.search(r'(?i)(?:^|[^a-z])pro(?:d(?:uction)?)?(?:$|[^a-z])',env['name']))

def required_env(d):
    env=get('env',d.get('env'))
    if not env: raise ValueError('Hãy chọn môi trường hợp lệ.')
    return env

def check_run(d,pid):
    env=required_env(d)
    key=env['id']
    account=get('accounts',d.get('account'))
    source=get('sources',d.get('source'))
    if d.get('account') and account.get('env')!=key:
        raise ValueError('Tài khoản không thuộc môi trường đã chọn.')
    if account and not account.get('secret'):
        raise ValueError('Vào Tài khoản → Sửa và nhập lại mật khẩu sau khi khôi phục.')
    if d.get('source') and source.get('envId')!=key:
        raise ValueError('Nguồn dữ liệu không thuộc môi trường đã chọn.')
    if not d.get('ids'): raise ValueError('Chọn kịch bản trước khi chạy.')
    for case_id in d['ids']:
        case=scoped('cases',case_id,pid)
        if case.get('envId')!=key:
            raise ValueError('Kịch bản không thuộc môi trường đã chọn.')
        if not account and any(s[0]=='Nhập' and s[2] in ('{{user}}','{{pass}}') for s in case['steps']):
            raise ValueError(f"{case['name']} cần tài khoản. Hãy chọn tài khoản thuộc môi trường đang chạy.")
        if not source and any(s[0]=='Dữ liệu' for s in case['steps']):
            raise ValueError('Hãy chọn nguồn dữ liệu của môi trường này.')
    if production(env) and d.get('confirmedProd')!=[key,env['url']]:
        raise ValueError('Cần xác nhận trước khi chạy trên Production. Hãy tải lại trang.')

def export_rows(kind,pid,env_id):
    return [r for r in rows(kind) if owner(r)==pid and
            (not env_id or (r.get('envId') or 'unassigned')==env_id)]

def api(d):
    op=d['op']
    k=d.get('kind')
    pid=d.get('project',DEFAULT)
    if op=='state' and not any(p['id']==pid for p in projects()):
        pid=projects()[0]['id']
    project_id(pid)
    def progress():
        snapshot={k:v for k,v in job.items() if k!='result'}
        if snapshot.get('recordProject',DEFAULT)!=pid: snapshot['steps']=[]
        if snapshot.get('project',DEFAULT)!=pid:
            snapshot['message']='Đang chạy dự án khác' if snapshot['busy'] else ''
        return snapshot
    if op=='progress': return progress()
    if op=='runDetail':
        run=scoped('runs',d['id'],pid)
        if not run: raise ValueError('Kết quả đã bị xóa. Hãy tải lại lịch sử.')
        return {'run':run}
    if op=='state':
        state={x:rows(x) for x in 'env accounts cases docs sources bugs'.split()}
        state['runs']=run_summaries()
        for env in state['env']: env['production']=production(env)
        for kind in ('cases','runs','bugs'):
            state[kind]=[r for r in state[kind] if owner(r)==pid]
        state.update(projects=projects(),archived=[p for p in projects(True) if p.get('archived')],project=pid)
        for a in state['accounts']: a['needsPassword']=not bool(a.pop('secret',None))
        return dict(**state,timeouts=wait_settings(),policy=retention(),job=progress(),ai=bool(os.getenv('OPENAI_API_KEY')))
    if op=='inspectStatus':
        if d['token']!=job.get('token'): raise ValueError('Phiên chọn đã kết thúc')
        return {key:job[key] for key in ('busy','message','result')}
    if op=='stop':
        if not d.get('token') or d['token']==job.get('token'): stop.set()
        return {}
    if op=='ai': return ai(d)
    with lock:
        if job['busy']: raise ValueError('Đang chạy, vui lòng đợi')
        project_id(pid)
        if op=='restoreProject': return change_project(d,d['target'])
        if op in ('archiveProject','deleteProject','projectPreview'): return change_project(d,pid)
        if op=='project':
            name=d['name'].strip()
            key=pid if d.get('rename') else uid()
            if not name or len(name)>100: raise ValueError('Tên dự án cần từ 1 đến 100 ký tự')
            if any(p['name'].casefold()==name.casefold() and p['id']!=key for p in projects(True)):
                raise ValueError('Tên dự án đã tồn tại')
            return put('projects',dict(id=key,name=name))
        if op=='moveCase': return move_case(d['id'],pid,d['destination'])
        if op=='assignSource':
            source=get('sources',d['id'])
            if not source: raise ValueError('Không tìm thấy nguồn dữ liệu.')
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
            if op=='run':
                playback_options(d)
                check_run(d,pid)
            job['project']=pid
            if op=='record':
                job['recordProject']=pid
                job['recordEnv']=d['env']
            stop.clear()
            job.update(busy=True,message='Đang mở Chrome…',mode=op,result=None,token=uid(),
                       current=0,total=len(d['ids']) if op=='run' else 0,completed=0,step=0,stepCount=0)
            if op=='record': job['steps']=[]
            threading.Thread(target=worker,args=(d,),daemon=True).start()
            return {'token':job['token']}
        if k not in ('env','accounts','cases','docs','sources','bugs'): raise ValueError('Sai nhóm')
        old=get(k,d.get('id'))
        if k in ('cases','bugs') and d.get('id'): old=scoped(k,d['id'],pid)
        if op=='delete' and old:
            if k=='env' and any(x.get('envId')==old['id'] for group in ('cases','sources') for x in rows(group)):
                raise ValueError('Môi trường còn kịch bản hoặc nguồn dữ liệu.')
            if k=='env' and any(a['env']==old['id'] for a in rows('accounts')): raise ValueError('Môi trường còn tài khoản')
            with closing(db()) as con,con: con.execute('DELETE FROM items WHERE id=?',(old['id'],))
            if old.get('file'): (DATA/old['file']).unlink(missing_ok=True)
            return {}
        if op=='upload':
            if k in ('cases','sources'): env_id=required_env(d)['id']
            raw=base64.b64decode(d['content'])
            ext=Path(d['name']).suffix.lower()
            if k=='docs' and ext in ('.doc','.docx','.pdf') or k=='sources' and ext=='.xlsx':
                if k=='sources': openpyxl.load_workbook(io.BytesIO(raw),read_only=True).close()
                file=uid()+ext
                (DATA/file).write_bytes(raw)
                put(k,dict(name=d['name'],file=file,**({'envId':env_id} if k=='sources' else {})))
            elif k=='cases' and ext=='.xlsx':
                groups={}
                book=openpyxl.load_workbook(io.BytesIO(raw),read_only=True,data_only=True)
                for row in book.active.iter_rows(min_row=2,max_col=5,values_only=True):
                    if all(x is None for x in row): continue
                    name,*s=['' if x is None else str(x) for x in row]
                    if not s[-1]: s.pop()
                    if not name.strip(): raise ValueError('Thiếu tên kịch bản')
                    groups.setdefault(name,[]).append(s)
                if not groups: raise ValueError('Tệp trống')
                for steps in groups.values(): validate(steps)
                for name,steps in groups.items(): put(k,dict(project=pid,envId=env_id,name=name,steps=steps))
            else: raise ValueError('Sai định dạng tệp')
            return {}
        if op!='save': raise ValueError('Yêu cầu không hợp lệ')
        v={'name':d['name'].strip(),'id':old.get('id',uid())}
        if not v['name']: raise ValueError('Thiếu tên')
        if k in ('cases','bugs'): v['project']=pid
        if k=='cases':
            v['envId']=required_env(d)['id']
            v['steps']=validate(d['steps'])
        elif k=='env':
            origin(d['url'])
            if old and origin(old['url'])!=origin(d['url']) and any(a['env']==old['id'] for a in rows('accounts')): raise ValueError('Tạo môi trường mới cho địa chỉ này')
            v['url']=d['url']
            v['production']=bool(d.get('production'))
            v['sso']=trusted_sso(d.get('sso',old.get('sso','')))
            if v['sso'] and v['sso']!=old.get('sso') and d.get('confirmSSO')!=v['sso']:
                raise ValueError('Hãy xác nhận địa chỉ đăng nhập SSO trước khi lưu.')
        elif k=='accounts':
            if not get('env',d['env']): raise ValueError('Thiếu môi trường')
            if not d['password'] and (old.get('env')!=d['env'] or not old.get('secret')): raise ValueError('Nhập mật khẩu')
            v.update(user=d['user'],role=d['role'],rights=d['rights'],env=d['env'],secret=secret(d['password']) if d['password'] else old['secret'])
        elif k=='bugs':
            if d['run']: scoped('runs',d['run'],pid)
            v.update(run=d['run'],detail=d['detail'],status=d['status'])
        else: raise ValueError('Sai nhóm')
        put(k,v)
        return {'id':v['id']}

transfer=qa_backup.Transfer()
def backup_request(action,raw=b'',token=''):
    checks=(validate,origin,trusted_sso)
    with lock:
        if job['busy']: raise ValueError('Hãy đợi công cụ chạy xong trước khi sao lưu hoặc khôi phục.')
        with closing(db()) as con:
            if action=='export': return qa_backup.build(con,DATA,checks)
            if action=='preview': return transfer.preview(raw,checks)
            if action!='restore': raise ValueError('Thao tác không hợp lệ.')
            result=transfer.restore(raw,token,con,DATA,checks)
            job.clear()
            job.update(busy=False,steps=[],message='')
            return result

class Handler(BaseHTTPRequestHandler):
    def send(self,b,mime='application/json',download=''):
        self.send_response(200)
        self.send_header('Content-Type',mime)
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('X-Frame-Options','DENY')
        if download: self.send_header('Content-Disposition','attachment; filename="'+download+'"')
        self.end_headers()
        self.wfile.write(b)
    def do_GET(self):
        if self.headers.get('Host')!=HOST: return self.send_error(403)
        if self.path in ('/','/demo'): return self.send((WEB/('index.html' if self.path=='/' else 'demo.html')).read_bytes(),'text/html;charset=utf-8')
        name=self.path[1:]
        filename,_,query=name.partition('?')
        if filename in ('cases.xlsx','runs.xlsx'):
            params=parse_qs(query)
            records=export_rows(filename[:-5],params.get('project',[DEFAULT])[0],params.get('env',[''])[0])
            return self.send(excel(filename[:-5],records),'application/octet-stream',filename)
        if name in ('sample.xlsx','sources.xlsx'): return self.send(excel(name[:-5]),'application/octet-stream',name)
        if name in [v['file'] for k in ('docs','sources') for v in rows(k)]: return self.send((DATA/name).read_bytes(),'application/octet-stream',name)
        if name and name in [v['shot'] for v in run_summaries()]: return self.send((DATA/name).read_bytes(),'image/png')
        self.send_error(404)
    def do_POST(self):
        if self.headers.get('Origin')!=URL or self.headers.get('Host')!=HOST: return self.send_error(403)
        try:
            size=int(self.headers['Content-Length'])
            if self.path in ('/backup/export','/backup/preview','/backup/restore'):
                if not 0<=size<=qa_backup.LIMIT: raise ValueError('Tệp vượt 256 MB.')
                res=backup_request(self.path.split('/')[-1],self.rfile.read(size),self.headers.get('X-Preview',''))
                if isinstance(res,bytes):
                    return self.send(res,'application/zip',time.strftime('QA_Backup_%Y%m%d_%H%M%S.zip'))
            elif self.path=='/api':
                if not 0<size<=30000000: raise ValueError('Tệp quá lớn')
                res=api(json.loads(self.rfile.read(size)))
            else: return self.send_error(404)
        except (zipfile.BadZipFile,KeyError,TypeError,AttributeError,json.JSONDecodeError):
            res={'error':'Tệp hoặc dữ liệu không hợp lệ. Kiểm tra lại bản sao QA Studio.'}
        except Exception as e: res={'error':str(e)}
        self.send(dump(res).encode())
if __name__=='__main__':
    if not rows('env') and not rows('cases') and not rows('projects'):
        demo=put('env',dict(name='Thử nghiệm nội bộ',url=URL+'/demo'))
        put('cases',dict(envId=demo['id'],name='Tạo đơn hàng mẫu',steps=[['Nhập','label=Khách hàng','Minh Anh'],['Bấm','Tạo đơn',''],['Thấy','Đã tạo đơn cho Minh Anh','']]))
    server=ThreadingHTTPServer(('127.0.0.1',8765),Handler)
    threading.Thread(target=cleanup_loop,daemon=True).start()
    webbrowser.open(URL)
    server.serve_forever()
