"""Portable QA Studio archives. Never extract user-supplied paths."""
import hashlib
import io
import json
import re
import secrets
import time
import uuid
import zipfile
from collections import Counter
from pathlib import Path
from .evidence import SHOT_FIELDS
from .steps import fixed_refs, validate_notes
from . import variables as qa_variables
from . import environments

LIMIT = 256 * 1024 * 1024
KINDS = {'projects','env','accounts','cases','sources','docs','runs','bugs','settings','audit','suites','variables'}
PROJECT_KINDS = ('cases','runs','bugs','suites','docs','variables',*environments.KINDS)
DOCUMENT_FILE = re.compile(r'[0-9a-f]{32}\.(?:docx?|pdf)')
KEY = re.compile('[0-9a-f]{32}|default')
MANIFEST = 'qa-studio.json'


def require(ok, message='Cấu trúc bản sao lưu không hợp lệ.'):
    if not ok:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False).encode()


def snapshot(con):
    result=[]
    for key,kind,raw in con.execute('SELECT id,k,v FROM items ORDER BY rowid'):
        value=json.loads(raw)
        if kind=='accounts':
            value.pop('secret',None)
        if kind=='variables':
            value=qa_variables.public(value)
        result.append([key,kind,value])
    return result


def validate_records(records, check_steps, check_url, check_sso, check_document_url):
    require(isinstance(records,list))
    ids=set()
    refs=set()
    projects={'default'}
    archived=set()
    variable_keys=set()
    envs={key for key,kind,_ in records if kind=='env'}
    for key,kind,v in records:
        require(kind in KINDS and key not in ids)
        ids.add(key)
        if kind=='settings':
            require(key in ('defaultRemoved','retention','timeouts'))
            if key=='defaultRemoved':
                require(v is True)
                projects.discard('default')
                continue
            if key=='retention':
                require(type(v['auto']) is bool and 1<=v['photos']<=v['days']<=90)
            else:
                require(all(type(v[k]) is int and 1<=v[k]<=300 for k in ('element','load','url')))
        else:
            require(KEY.fullmatch(key) and (key!='default' or kind=='projects'))
        require(isinstance(v,dict) and v.get('id')==key)
        if kind in ('settings','audit'):
            continue
        require(isinstance(v['name'],str))
        for field in ('project','case','accountId','sourceId','envId','run'):
            if v.get(field): require(KEY.fullmatch(v[field]))
        if kind=='projects':
            projects.add(key)
            if v.get('archived'): archived.add(key)
        elif kind=='accounts':
            require('secret' not in v and KEY.fullmatch(v['env']))
            require(all(isinstance(v[k],str) for k in ('user','role','rights')))
        elif kind=='env':
            check_url(v['url'])
            if 'legacyEnv' in v: require(KEY.fullmatch(v['legacyEnv']))
            if v.get('sso'): check_sso(v['sso'])
        elif kind=='variables':
            qa_variables.check_name(v['name'])
            require(v['envId'] in envs and type(v['sensitive']) is bool and isinstance(v['note'],str))
            require('secret' not in v and ('value' not in v if v['sensitive'] else isinstance(v['value'],str)))
            identity=(v['project'],v['envId'],v['name'])
            require(identity not in variable_keys)
            variable_keys.add(identity)
        elif kind=='suites':
            require(isinstance(v.get('legacyName',''),str))
            require(type(v.get('order',0)) is int and v.get('order',0)>=0)
            require(v.get('priority','Trung bình') in ('Cao','Trung bình','Thấp'))
            require(KEY.fullmatch(v['envId']) and type(v['stopOnError']) is bool)
            require(isinstance(v['ids'],list) and v['ids'] and all(KEY.fullmatch(i) for i in v['ids']))
            require(len(set(v['ids']))==len(v['ids']))
        elif kind in ('cases','runs'):
            check_steps(v['steps'])
            if kind=='cases':
                validate_notes(v.get('notes',[]),len(v['steps']))
                attachments=fixed_refs(v)
                require(not refs.intersection(attachments),'Tệp cố định phải thuộc một kịch bản.')
                refs.update(attachments)
            if kind=='runs':
                require(v['status'] in ('Đạt','Lỗi','Đã dừng','Bỏ qua') and isinstance(v['date'],str))
                require(type(v['seconds']) in (int,float) and isinstance(v['error'],str))
                for metric in v.get('metrics',[]):
                    require(isinstance(metric,dict))
                    for field in ('ms','timeout'):
                        require(metric.get(field) is None or type(metric[field]) in (int,float))
                for field in SHOT_FIELDS:
                    if v.get(field):
                        require(re.fullmatch(r'[0-9a-f]{32}\.png',v[field]))
                        refs.add(v[field])
        elif kind=='docs':
            require(isinstance(v.get('note',''),str) and len(v.get('note',''))<=1000)
            require(('url' in v) != ('file' in v))
            if 'url' in v:
                check_document_url(v['url'])
            else:
                require(DOCUMENT_FILE.fullmatch(v['file']))
                refs.add(v['file'])
        elif kind=='sources':
            require(re.fullmatch(r'[0-9a-f]{32}\.xlsx',v['file']))
            refs.add(v['file'])
    require(projects-archived,'Cần ít nhất một dự án hoạt động.')
    # Older archives stored documents globally, even after deletion of the default project.
    legacy_project='default' if 'default' in projects else next(
        key for key,k,_ in records if k=='projects' and key not in archived)
    for _,kind,v in records:
        if kind=='docs': v.setdefault('project',legacy_project)
        if kind in environments.KINDS and v.get('project') is None:
            continue
        if kind in PROJECT_KINDS:
            require(v.get('project','default') in projects)
    return refs


def build(con,folder,checks):
    records=snapshot(con)
    refs=validate_records(records,*checks)
    files={}
    out=io.BytesIO()
    total=0
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        for name in sorted(refs):
            path=folder/name
            require(not path.is_symlink())
            if not path.exists():
                files[name]=None
                continue
            total+=path.stat().st_size
            require(total<=LIMIT,'Dữ liệu vượt 256 MB.')
            data=path.read_bytes()
            files[name]=digest(data)
            z.writestr('files/'+name,data)
        body=dict(format='qa-studio-1',date=time.strftime('%Y-%m-%d %H:%M:%S'),
                  records=records,files=files)
        manifest=encode(body)
        require(total+len(manifest)<=LIMIT and len(files)<10000,'Bản sao vượt giới hạn.')
        z.writestr(MANIFEST,manifest)
    require(out.tell()<=LIMIT,'ZIP vượt 256 MB.')
    return out.getvalue()


def unpack(raw,checks):
    require(0<len(raw)<=LIMIT,'Tệp trống hoặc vượt 256 MB.')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names=z.namelist()
        require(MANIFEST in names,'Cần ZIP toàn bộ xuất từ Cài đặt chung của QA Studio.')
        require(len(names)<=10000 and len(names)==len(set(names)))
        require(sum(i.file_size for i in z.infolist())<=LIMIT,'Dữ liệu giải nén vượt 256 MB.')
        body=json.loads(z.read(MANIFEST))
        require(body['format']=='qa-studio-1' and isinstance(body['date'],str))
        refs=validate_records(body['records'],*checks)
        require(set(body['files'])==refs)
        available={name for name in refs if body['files'][name] is not None}
        require(set(names)=={MANIFEST}|{'files/'+n for n in available})
        for name in available:
            require(digest(z.read('files/'+name))==body['files'][name],
                    'Tệp đính kèm không khớp bản sao lưu.')
    return body


def summary(body):
    counts=Counter(k for _,k,_ in body['records'])
    if not any(i in ('default','defaultRemoved') for i,_,_ in body['records']):
        counts['projects']+=1
    missing=list(body['files'].values()).count(None)
    return dict(counts=counts,date=body['date'],missing=missing,files=len(body['files'])-missing)


class Transfer:
    def __init__(self):
        self.pending=None

    def preview(self,raw,checks):
        self.pending=None
        info=summary(unpack(raw,checks))
        token=secrets.token_hex(24)
        self.pending=(token,digest(raw),time.monotonic()+600)
        return dict(**info,token=token)

    def restore(self,raw,token,con,folder,checks,before_commit=None):
        require(self.pending and self.pending[:2]==(token,digest(raw))
                and self.pending[2]>=time.monotonic(),'Hãy kiểm tra lại tệp trước khi khôi phục.')
        self.pending=None
        body=unpack(raw,checks)
        created=[]
        try:
            with con:
                con.execute('BEGIN IMMEDIATE')
                previous=build(con,folder,checks)
                old=unpack(previous,checks)
                name='QA_before_restore_'+time.strftime('%Y%m%d_%H%M%S_')+uuid.uuid4().hex[:8]+'.zip'
                with (folder/name).open('xb') as f:
                    f.write(previous)
                require(digest((folder/name).read_bytes())==digest(previous),'Không xác minh được bản sao tự động.')
                mapping={}
                with zipfile.ZipFile(io.BytesIO(raw)) as z:
                    for filename,checksum in body['files'].items():
                        path=folder/(uuid.uuid4().hex+Path(filename).suffix)
                        mapping[filename]=path.name
                        if checksum is None: continue
                        with path.open('xb') as f:
                            created.append(path)
                            f.write(z.read('files/'+filename))
                        require(digest(path.read_bytes())==checksum)
                con.execute('DELETE FROM items')
                for key,kind,v in body['records']:
                    if kind in ('docs','sources') and 'file' in v: v['file']=mapping[v['file']]
                    if kind=='cases' and v.get('fixedFiles'):
                        v['fixedFiles']={i:mapping[ref] for i,ref in v['fixedFiles'].items()}
                    if kind=='runs':
                        for field in SHOT_FIELDS:
                            if v.get(field): v[field]=mapping[v[field]]
                    if kind=='accounts': v['secret']=''
                    con.execute('INSERT INTO items(id,k,v) VALUES(?,?,?)',(key,kind,encode(v).decode()))
                environments.migrate(con)
                if before_commit:
                    before_commit()
        except Exception:
            for path in created:
                path.unlink(missing_ok=True)
            raise
        failed=0
        for filename in old['files']:
            try: (folder/filename).unlink(missing_ok=True)
            except OSError: failed+=1
        return dict(backup=name,failed=failed)
