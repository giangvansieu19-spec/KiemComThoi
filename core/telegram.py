"""Shared Telegram connection with project and environment filters."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import json
import re
import threading
import time

import openpyxl
import requests
from .reports import RESULT_LABELS


DEFAULTS = dict(enabled=False, chat='', mode='fail', envs=[], details=True, photo=False, excel=False)
TOKEN = re.compile(r'[0-9]{5,16}:[A-Za-z0-9_-]{25,100}')
CHAT = re.compile(r'-?[1-9][0-9]{0,18}')
delivery = {}
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='telegram')
_pending = set()
_lock = threading.RLock()


def pending():
    with _lock:
        return bool(_pending)


def _finished(future):
    with _lock:
        _pending.discard(future)

SHARED = 'shared'
PROJECT = re.compile(r'default|[a-f0-9]{32}')


def path(folder, pid):
    if pid != SHARED and not PROJECT.fullmatch(pid):
        raise ValueError('Dự án không hợp lệ.')
    return folder / 'telegram' / (pid + '.json')


def read_config(folder, pid):
    file = path(folder, pid)
    if not file.exists():
        return {}
    cfg = json.loads(file.read_text(encoding='utf8'))
    if (not isinstance(cfg,dict)
            or any(not isinstance(cfg.get(key),type(default)) for key,default in DEFAULTS.items())
            or any(not isinstance(key,str) for key in cfg['envs'])
            or cfg['mode'] not in ('fail','all','flow')
            or not isinstance(cfg.get('secret',''),str)
            or (cfg['enabled'] and (not cfg.get('secret') or not CHAT.fullmatch(cfg['chat'])))
            or (pid==SHARED and (type(cfg.get('allProjects')) is not bool
                or not isinstance(cfg.get('projectIds'),list)
                or any(not isinstance(key,str) or not PROJECT.fullmatch(key) for key in cfg['projectIds'])))):
        raise ValueError('Cấu hình Telegram không hợp lệ.')
    return cfg


def legacy_ids(folder):
    return [f.stem for f in (folder/'telegram').glob('*.json') if PROJECT.fullmatch(f.stem)]


def load(folder, pid):
    if path(folder, SHARED).exists():
        return read_config(folder, SHARED)
    # Keep existing connections scoped until the user explicitly saves.
    ids = legacy_ids(folder)
    owner = ids[0] if len(ids)==1 else pid
    old = read_config(folder, owner)
    return dict(old, allProjects=False, projectIds=[owner]) if old else {}


def applies(config, pid):
    return config.get('allProjects') is True or pid in config.get('projectIds', [])


def public(folder, pid):
    try:
        config = load(folder, pid)
    except (OSError, ValueError):
        return dict(DEFAULTS, saved=False, invalid=True,
                    status='Không đọc được cấu hình Telegram. Kiểm tra tệp hoặc đặt lại kết nối.')
    return dict({k:config.get(k, v) for k, v in DEFAULTS.items()},
                allProjects=config.get('allProjects',False), projectIds=config.get('projectIds',[pid]),
                scopedEnvs=config.get('scopedEnvs',False),
                multipleLegacy=not path(folder,SHARED).exists() and len(legacy_ids(folder))>1,
                saved=bool(config.get('secret')), status=delivery.get(pid, ''))


def save(folder, pid, config):
    file = path(folder, pid)
    file.parent.mkdir(exist_ok=True)
    temp = file.with_suffix('.tmp')
    temp.write_text(json.dumps(config), encoding='utf8')
    temp.replace(file)


def forget(folder, pid):
    if path(folder,SHARED).exists():
        for key in legacy_ids(folder):
            path(folder,key).unlink(missing_ok=True)
        path(folder,SHARED).unlink(missing_ok=True)
    else:
        ids = legacy_ids(folder)
        path(folder,ids[0] if len(ids)==1 else pid).unlink(missing_ok=True)
    delivery.clear()


def remove_project(folder, pid):
    path(folder, pid).unlink(missing_ok=True)
    config = read_config(folder,SHARED)
    if pid in config.get('projectIds',[]):
        config['projectIds'].remove(pid)
        if not config['projectIds']:
            config['enabled'] = False
        save(folder,SHARED,config)
    delivery.pop(pid, None)


def disable_all(folder):
    # A restored project can reuse a local project ID, especially "default".
    for file in (folder/'telegram').glob('*.json'):
        if file.stem==SHARED or PROJECT.fullmatch(file.stem):
            config=read_config(folder,file.stem)
            if config.get('enabled'):
                save(folder,file.stem,dict(config,enabled=False))
    delivery.clear()


def prepare_data_change(folder, project=None):
    """Finish connection changes before SQLite commits the corresponding data."""
    try:
        if project is None:
            disable_all(folder)
        else:
            remove_project(folder,project)
    except (ValueError,OSError) as exc:
        raise ValueError('Chưa thay đổi dữ liệu. Hãy kiểm tra cấu hình Telegram và quyền ghi thư mục data/telegram.') from exc


def token_for(config, secret):
    try:
        token = secret(config['secret'], True)
    except Exception:
        raise ValueError('Nhập lại Bot Token trên máy này.') from None
    if not TOKEN.fullmatch(token):
        raise ValueError('Bot Token không đúng định dạng.')
    return token


def call(token, method, fields, files=None):
    try:
        response = requests.post('https://api.telegram.org/bot'+token+'/'+method,
                                 data=fields, files=files, timeout=(4, 12), allow_redirects=False)
        body = response.json()
        if response.status_code == 200 and body.get('ok'):
            return body['result']
        code = response.status_code
    except (requests.RequestException, ValueError, KeyError, AttributeError):
        # Transport errors can include the full URL and token.
        raise ValueError('Không kết nối được Telegram. Kiểm tra mạng và thử lại.') from None
    raise ValueError({400:'Kiểm tra Chat ID và quyền gửi của bot.',
                      401:'Bot Token không hợp lệ hoặc đã bị thu hồi.',
                      403:'Bot bị chặn hoặc chưa có quyền gửi vào cuộc trò chuyện.',
                      409:'Bot đang dùng webhook hoặc có chương trình khác đọc tin nhắn. Hãy nhập Chat ID thủ công.',
                      429:'Telegram giới hạn số lần gửi. Thử lại sau.'}.get(code,'Telegram từ chối yêu cầu.'))


def chats(token):
    # No offset: never acknowledge updates or change an existing webhook.
    found = {}
    for update in call(token, 'getUpdates', {'timeout':0, 'limit':100}):
        message = update.get('message', {})
        if not re.fullmatch(r'/(?:start|qa_id)(?:@\w+)?', message.get('text','').strip()):
            continue
        chat = message.get('chat', {})
        key = str(chat.get('id',''))
        if CHAT.fullmatch(key):
            found[key] = (chat.get('title') or chat.get('first_name') or 'Telegram')[:80]
    return [{'id':key, 'name':title} for key,title in found.items()]


def configure(folder, pid, data, environments, secret, projects=None):
    old = load(folder, pid)
    supplied = data.get('botToken','').strip()
    if supplied and not TOKEN.fullmatch(supplied):
        raise ValueError('Bot Token không đúng định dạng.')
    if data['op']=='telegramChats':
        return {'chats':chats(supplied or token_for(old, secret))}
    chat = data.get('chat','').strip()
    if data['op']=='testTelegram':
        if not CHAT.fullmatch(chat):
            raise ValueError('Nhập Chat ID dạng số, giữ dấu trừ của nhóm.')
        call(supplied or token_for(old, secret), 'sendMessage',
             {'chat_id':chat, 'text':'✅ QA Studio · Kết nối Telegram thành công.'})
        return {}
    envs = data.get('envs', [])
    if not isinstance(envs,list) or any(key not in environments for key in envs):
        raise ValueError('Kiểm tra lại môi trường đã chọn.')
    mode = data.get('mode','fail')
    if mode not in ('fail','all','flow'):
        raise ValueError('Chọn điều kiện thông báo.')
    config = {k:data.get(k, DEFAULTS[k]) is True for k in ('enabled','photo','details','excel')}
    all_projects = data.get('allProjects',False) is True
    ids = [] if all_projects else data.get('projectIds',[pid])
    if not all_projects and (not isinstance(ids,list) or not ids or
            any(not isinstance(i,str) or i not in (projects or {pid}) for i in ids)):
        raise ValueError('Hãy chọn ít nhất một dự án hợp lệ.')
    if not all_projects and any(environments[key] not in ids for key in envs):
        raise ValueError('Môi trường Telegram không thuộc dự án đã chọn.')
    config.update(chat=chat, mode=mode, envs=envs, scopedEnvs=True, allProjects=all_projects, projectIds=list(dict.fromkeys(ids)))
    if supplied:
        config['secret'] = secret(supplied)
    elif old.get('secret'):
        config['secret'] = old['secret']
    if config['enabled']:
        if not CHAT.fullmatch(chat):
            raise ValueError('Nhập Chat ID dạng số, giữ dấu trừ của nhóm.')
        token = token_for(config, secret)
        if supplied or not old.get('enabled') or chat!=old.get('chat'):
            call(token,'getChat',{'chat_id':chat})
    save(folder,SHARED,config)
    delivery.clear()
    if len(legacy_ids(folder))==1:
        for key in legacy_ids(folder):
            path(folder,key).unlink(missing_ok=True)
    return {}


def title(value):
    text = TOKEN.sub('…',' '.join(value.split()))
    text = re.sub(r'https?://\S+|\{\{.*?\}\}|[\w-]{25,}|\b\d{9,}\b','…',text,flags=re.I)
    return text[:90]


def entry(run):
    step = run.get('failedStep') or 0
    group = run.get('failureGroup','')
    reason = group if group in ('Lỗi thao tác','Sai kết quả','Lỗi cấu hình') else ''
    if run.get('pageBusy'):
        reason = 'Trang chưa sẵn sàng'
    elif step and 'Timeout' in run.get('error','') and not run.get('protected'):
        reason = 'Quá thời gian chờ'
    return dict(name=title(run['name']), flow=title(run.get('flowName','')),
                status=RESULT_LABELS[run['status']], seconds=run['seconds'], step=step,
                action=run['steps'][step-1][0] if step else '', reason=reason,
                protected=bool(run.get('protected')),
                photo=run.get('shot') if run.get('markKind','none')!='none' else None)


def summary(report, details):
    rows, total = report['rows'], report['total']
    counts = Counter(row['status'] for row in rows)
    flow = report['flows']
    lines = ['QA STUDIO  •  '+report['project'], report['env']+'  ·  '+
             (flow[0] if len(flow)==1 else f'{len(flow)} luồng' if flow else 'Chạy độc lập'),
             report['date']+f"  ·  {report['seconds']:.1f} giây", '',
             f"✅ PASS {counts['PASS']}/{total}  ·  ❌ FAIL {counts['FAIL']}",
             f"NOT RUN {total-len(rows)}  ·  SKIPPED {counts['SKIPPED']}  ·  STOPPED {counts['STOPPED']}"]
    if total:
        lines.append(f"Tỷ lệ PASS trên tổng số đã chọn · {100*counts['PASS']/total:.1f}%")
    if report['failed']:
        lines.append('⚠ Lượt chạy gặp lỗi hệ thống.')
    elif report['stopped']:
        lines.append('Đã dừng theo yêu cầu.')
    if details:
        for row in rows:
            if row['status']!='FAIL':
                continue
            if len('\n'.join(lines))>1550:
                lines.append('Xem thêm trong Lịch sử QA Studio.')
                break
            lines.extend(['', '❌ '+(row['flow']+' / ' if len(flow)>1 else '')+row['name'],
                          (f"Bước {row['step']} · {row['action']} · " if row['step'] else '')+row['reason']])
    return '\n'.join(lines)


def spreadsheet(report, details):
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = 'QA Studio'
    sheet.append(['Luồng','Kịch bản','Kết quả','Giây']+(['Bước lỗi','Thao tác','Nhóm lỗi'] if details else []))
    for row in report['rows']:
        extra = [row['step'] or '',row['action'],row['reason']] if details else []
        sheet.append([row['flow'],row['name'],row['status'],row['seconds'],*extra])
    for cells in sheet:
        for cell in cells:
            if isinstance(cell.value,str):
                cell.data_type='s'
    for col,width in zip('ABCDEFG',(30,50,14,10,12,22,28)):
        sheet.column_dimensions[col].width=width
    sheet.freeze_panes='A2'
    output=BytesIO()
    book.save(output)
    return output.getvalue()


def deliver(folder, pid, config, report, secret):
    def current():
        return load(folder,pid)==config and config['enabled'] and applies(config,pid)

    try:
        if not current():
            return
        token = token_for(config,secret)
        target = {'chat_id':config['chat']}
        call(token,'sendMessage',dict(target,text=summary(report,config['details']),disable_web_page_preview=True))
        if config['excel'] and current():
            content=spreadsheet(report,config['details'])
            if not current(): return
            call(token,'sendDocument',target,{'document':('QA-Studio.xlsx',content)})
        if config['photo'] and current() and not any(r['protected'] for r in report['rows']):
            for r in report['rows']:
                if r['status']!='FAIL' or not re.fullmatch(r'[0-9a-f]{32}\.png',r['photo'] or ''):
                    continue
                image=folder/r['photo']
                if image.is_file() and not image.is_symlink() and image.stat().st_size<=10_000_000:
                    content=image.read_bytes()
                    if not current(): return
                    call(token,'sendPhoto',dict(target,caption='Ảnh lỗi · '+r['name']),
                         {'photo':('QA-error.png',content)})
                    break
        status='Đã gửi báo cáo'
    except Exception:
        status='Không gửi được đầy đủ báo cáo. Kiểm tra kết nối và quyền của bot.'
    try:
        if current():
            delivery[pid]=time.strftime('%H:%M:%S')+' · '+status
    except (OSError,ValueError):
        return


def expand_legacy_envs(config,envs):
    if config.pop('scopedEnvs',False) or not config.get('envs'):
        return
    chosen=set(config['envs'])
    config['envs']=[e['id'] for e in envs if applies(config,e.get('project')) and
                    (e['id'] in chosen or e.get('legacyEnv') in chosen)] or config['envs']


def schedule(folder, pid, env, report, secret, legacy=None):
    config=load(folder,pid)
    if not config.get('enabled') or not applies(config,pid):
        return
    if config['envs'] and env not in config['envs'] and (config.get('scopedEnvs') or legacy not in config['envs']):
        return
    if config['mode']=='flow' and (not report['flows'] or report['stopped'] or report['failed']):
        return
    if config['mode']=='fail' and not report['failed'] and not any(r['status']=='FAIL' for r in report['rows']):
        return
    delivery[pid]='Đang gửi báo cáo…'
    with _lock:
        future=_executor.submit(deliver,folder,pid,config,report,secret)
        _pending.add(future)
        future.add_done_callback(_finished)
