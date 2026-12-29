"""Upgrade global environments without changing existing case or run IDs."""
from collections import defaultdict
from contextlib import closing
import json
import sqlite3
import time
from uuid import uuid4


KINDS = ('env','accounts','sources')
REFERENCES = ('cases','suites','variables','runs')


def write(con, kind, record):
    con.execute('INSERT INTO items(id,k,v) VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET v=excluded.v',
                (record['id'],kind,json.dumps(record,ensure_ascii=False)))


def migrate(con):
    """Called inside the startup or restore transaction. A null owner means pending."""
    data=defaultdict(list)
    for kind,raw in con.execute("SELECT k,v FROM items WHERE k IN ('env','accounts','sources','cases','runs','suites','variables')"):
        data[kind].append(json.loads(raw))
    owners=defaultdict(set)
    links=defaultdict(set)
    for kind in REFERENCES:
        for row in data[kind]:
            pid=row.get('project','default')
            env=row.get('envId')
            if env:
                owners[env].add(pid)
            if kind=='runs':
                for field in ('accountId','sourceId'):
                    if row.get(field):
                        links[row[field]].add(pid)
    # Keep one original ID and create a separate environment per additional owner.
    mapping={}
    for env in data['env']:
        key=env['id']
        if 'project' in env:
            mapping[key]={env['project']:key}
            continue
        projects=sorted(owners[key]) or [None]
        mapping[key]={}
        for index,pid in enumerate(projects):
            target=key if not index else uuid4().hex
            mapping[key][pid]=target
            record=dict(env,id=target,project=pid)
            if index:
                record['legacyEnv']=key
            write(con,'env',record)

    resources={}
    for kind,field in [('accounts','env'),('sources','envId')]:
        for old in data[kind]:
            if 'project' in old:
                if old['project'] and old.get(field) in mapping and old['project'] not in mapping[old[field]]:
                    raise ValueError('Tài khoản hoặc nguồn Excel không thuộc môi trường của dự án.')
                continue
            key=old['id']
            choices=mapping.get(old.get(field),{})
            # Never copy unused credentials to every project sharing an old URL.
            used=links[key].intersection(choices)
            targets=sorted(used) or (list(choices) if len(choices)==1 else [None])
            for index,pid in enumerate(targets):
                target=key if not index else uuid4().hex
                record=dict(old,id=target,project=pid)
                if pid:
                    record[field]=choices[pid]
                write(con,kind,record)
                resources[key,pid]=target
    for kind in REFERENCES:
        for row in data[kind]:
            pid=row.get('project','default')
            updates={}
            env=row.get('envId')
            if env in mapping:
                if pid not in mapping[env]:
                    raise ValueError('Dữ liệu tham chiếu môi trường thuộc dự án khác.')
                updates['envId']=mapping[env][pid]
            if kind=='runs':
                for field in ('accountId','sourceId'):
                    if (row.get(field),pid) in resources:
                        updates[field]=resources[row[field],pid]
            if any(row[k]!=v for k,v in updates.items()):
                write(con,kind,dict(row,**updates))


def upgrade(folder):
    """Take a verified local SQLite snapshot before modifying a legacy database."""
    path=folder/'qa.db'
    with closing(sqlite3.connect(path)) as con,con:
        con.execute('BEGIN IMMEDIATE')
        if not con.execute("""SELECT 1 FROM items WHERE k IN ('env','accounts','sources')
                              AND json_type(v,'$.project') IS NULL LIMIT 1""").fetchone():
            return
        name='QA_before_env_'+time.strftime('%Y%m%d_%H%M%S_')+uuid4().hex[:8]+'.db'
        with closing(sqlite3.connect(path)) as src,closing(sqlite3.connect(folder/name)) as dst:
            src.backup(dst)
            if dst.execute('PRAGMA quick_check').fetchone()!=('ok',):
                raise ValueError('Không xác minh được bản sao trước khi chuyển đổi môi trường.')
        migrate(con)
        return name


def pending(state):
    """Expose only matching metadata, never credentials or workbook paths."""
    items=[]
    envs={e['id']:e for e in state['env']}
    for kind in KINDS:
        for row in state[kind]:
            if row.get('project') is not None:
                continue
            ref=row.get('env' if kind=='accounts' else 'envId')
            if ref in envs and not envs[ref].get('project'):
                continue  # The parent assignment includes its linked records.
            items.append(dict(kind=kind,id=row['id'],name=row['name'],ref=ref,
                              url=row.get('url','') if kind=='env' else ''))
    return items


def assign(con,kind,key,pid,destination=None):
    """Resolve pending environments and dependent records as one transaction."""
    if kind not in KINDS:
        raise ValueError('Loại dữ liệu không hợp lệ.')
    con.execute('BEGIN IMMEDIATE')
    row=con.execute('SELECT v FROM items WHERE k=? AND id=?',(kind,key)).fetchone()
    if not row or json.loads(row[0]).get('project') is not None:
        raise ValueError('Dữ liệu đã được gán hoặc đã bị xóa.')
    record=dict(json.loads(row[0]),project=pid)
    if kind=='env':
        for group,field in [('accounts','env'),('sources','envId')]:
            con.execute("""UPDATE items SET v=json_set(v,'$.project',?)
                WHERE k=? AND json_extract(v,'$.project') IS NULL AND json_extract(v,?)=?""",
                (pid,group,'$.'+field,key))
    else:
        field='env' if kind=='accounts' else 'envId'
        old=record.get(field)
        if old and destination['id']!=old and destination.get('legacyEnv')!=old:
            raise ValueError('Hãy chọn đúng môi trường gốc của dữ liệu này.')
        record[field]=destination['id']
    write(con,kind,record)
