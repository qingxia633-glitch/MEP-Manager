"""Personal case journal. No quantity authority; see EXPERIENCE16.md."""
from collections import Counter
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import time
import uuid


CATEGORIES = ('图形识别','图例说明','计量规则','安装高度','回路连接','错误案例','工程指标','合同规则','个人经验','冲突失效')
GRADES = dict(A='通用审核',B='项目审核',C='指定对象',D='经验候选',E='错误与拒绝',F='待核')
EMPTY = '0'*64


def canonical(x):
    return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)


def stamp(x):
    return hashlib.sha256(canonical(x).encode()).hexdigest()


def need(test, why='经验资料不一致，已保留原库'):
    if not test:
        raise ValueError(why)


def entry(identity, title, text, source, scope, facts, category='个人经验', grade='D', **extra):
    need(category in CATEGORIES and grade in GRADES and source and scope and identity)
    return dict(id=stamp(identity), title=title, text=text, source=source, scope=scope,
                facts=facts, category=category, grade=grade, enabled=True, active=True,
                auto=False, uses=0, corrections=0, note='', conditions='仅供核对原对象与区段',
                exceptions='新图另核。不能据此计量或采购', **extra)


def caution(row):
    return row['grade']=='E' or row['category'] in ('错误案例','冲突失效')


def validate_case(row):
    need(type(row) is dict and row.get('grade') in GRADES and row.get('category') in CATEGORIES
         and row.get('auto') is False and type(row.get('enabled')) is bool and type(row.get('active')) is bool
         and all(type(row.get(k)) is str for k in ('id','title','text','conditions','exceptions','note'))
         and all(type(row.get(k)) is int and row[k]>=0 for k in ('uses','corrections'))
         and all(type(row.get(k)) is dict for k in ('source','scope','facts'))
         and row['id'] and row['scope'] and row['source'], '经验记录缺少来源或授权状态异常')
    if 'workspace' in row:
        need(type(row['workspace']) is str and row['workspace'] and row['grade'] in ('D','E')
             and row.get('assumption') is True and type(row['facts'].get('after')) is dict)
    if 'approved' in row:
        need(type(row['approved']) is bool and row.get('grade')==('D' if row['approved'] else 'E')
             and row['source'].get('rule') and type(row['source'].get('version')) is int)


def validate_meta(meta):
    seen=set()
    for k,v in meta:
        need(isinstance(k,str) and k not in seen and type(v) is str and
             ((k=='off' and v=='1') or ((k=='seedfile' or k.startswith('batch:'))
             and re.fullmatch(r'[0-9a-f]{64}',v))), '备份元数据冲突或版本不符')
        seen.add(k)


class Library:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(exist_ok=True,parents=True)
        self.db = self.root/'工程经验.sqlite3'

    @contextmanager
    def open(self):
        db = sqlite3.connect(self.db,timeout=5)
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                v = db.execute('PRAGMA user_version').fetchone()[0]
                need(v in (0,1,2),'库版本较新，请更新工作台')
                if v == 0:
                    db.execute('CREATE TABLE journal(n INTEGER PRIMARY KEY, k TEXT, v INTEGER, data TEXT, pin TEXT, UNIQUE(k,v))')
                    db.execute('CREATE TABLE meta(k TEXT PRIMARY KEY, value TEXT)')
                if v < 2:
                    db.execute('CREATE VIEW latest AS SELECT * FROM journal j WHERE v=(SELECT max(v) FROM journal WHERE k=j.k)')
                    db.execute('PRAGMA user_version=2')
                yield db
        finally:
            db.close()

    @staticmethod
    def get(db,k,v=None):
        row = db.execute('SELECT data FROM journal WHERE k=? AND v=?',(k,v)).fetchone() if v else db.execute(
            'SELECT data FROM latest WHERE k=?',(k,)).fetchone()
        return json.loads(row[0]) if row else None

    @staticmethod
    def append(db, item, why):
        validate_case(item)
        k = item['id']
        old = Library.get(db,k)
        obj = dict(item,version=1+int(old['version'] if old else 0),when=time.time_ns(),change=why)
        last = db.execute('SELECT pin FROM journal ORDER BY n DESC LIMIT 1').fetchone()
        db.execute('INSERT INTO journal(k,v,data,pin) VALUES(?,?,?,?)',
                   (k,obj['version'],canonical(obj),stamp([last[0] if last else EMPTY,obj])))
        return obj

    def migrate(self, rows, batch):
        with self.open() as db:
            old = db.execute('SELECT value FROM meta WHERE k=?',('batch:'+batch,)).fetchone()
            digest = stamp(rows)
            need(not old or old[0]==digest,'同批经验内容已变化，请核对来源版本')
            if old:
                return 0
            count = 0
            for row in rows:
                validate_case(row)
                previous = self.get(db,row['id'],1)
                if previous:
                    need(all(previous[k]==v for k,v in row.items()),'历史身份重复且证据不同')
                    continue
                need(row['grade'] in GRADES and not row['auto'] and row['category'] in CATEGORIES)
                self.append(db,row,'历史引入')
                count += 1
            db.execute('INSERT INTO meta VALUES(?,?)',('batch:'+batch,digest))
            return count

    def change(self,k,version,mode,value=None):
        with self.open() as db:
            old = self.get(db,k)
            need(type(version) is int and old and old['version']==version,'经验已更新，请重开条目')
            new = dict(old)
            if mode=='enable':
                need(type(value) is bool)
                new['enabled']=value
            elif mode=='note':
                need(isinstance(value,str) and len(value)<=1500)
                new['note']=value
            elif mode=='revert':
                src=self.get(db,k,value)
                need(src and type(value)is int and 1<=value<version)
                for x in ('enabled','note'):
                    new[x]=src[x]
            else:
                raise ValueError('请指定修改方式')
            return self.append(db,new,mode)

    def feedback(self,k,v,scope,accept,reason):
        need(type(accept)is bool and isinstance(reason,str) and reason.strip() and len(reason)<500)
        with self.open() as db:
            need(not db.execute("SELECT 1 FROM meta WHERE k='off'").fetchone(),'已暂停学习')
            rule=self.get(db,k)
            need(type(v) is int and rule and rule['active'] and rule['enabled'] and rule['version']==v,'推荐已变更，请重新核对')
            need(type(scope) is dict and scope and 'approved' not in rule
                 and rule['category'] not in ('合同规则','冲突失效') and '演练' not in rule['source'].get('origin',''),
                 '请选择有效提示和本次范围')
            if accept:
                need(not caution(rule) and rule['grade']!='F' and
                     (rule['grade'] not in ('B','C') or rule['scope']==scope),
                     '待核、错误样本或其他范围的历史裁定不能直接采纳')
            ident=['feedback',k,scope]
            old=self.get(db,stamp(ident))
            if old and old['active'] and old['enabled'] and old['approved']==accept and old['text']==reason:
                return old
            key='uses' if accept else 'corrections'
            rule[key]+=1
            self.append(db,rule,'采纳提示' if accept else '拒绝提示')
            item=entry(ident,rule['title'],reason,dict(rule=k,version=v),scope,rule['facts'],
                       '个人经验' if accept else '错误案例','D' if accept else 'E',approved=accept)
            return self.append(db,item,'人工反馈')

    def events(self,project,active,added):
        """Update only previously observed edits or this one save. Never mine a reopened history."""
        with self.open() as db:
            off=db.execute("SELECT value FROM meta WHERE k='off'").fetchone()
            for (raw,) in db.execute("SELECT data FROM latest WHERE json_extract(data,'$.workspace')=?",(project,)).fetchall():
                rec=json.loads(raw)
                on=rec['id'] in active
                if on!=rec['active']:
                    self.append(db,dict(rec,active=on),'恢复操作' if on else '撤回操作')
            if off or not added:
                return False
            inserted=False
            for row in added:
                need(row['workspace']==project and row['id'] in active)
                if not self.get(db,row['id']):
                    self.append(db,row,'保存时记录')
                    inserted=True
            return inserted

    def listing(self,q='',group='',page=0,project='',limit=24):
        with self.open() as db:
            params=[]
            where=[]
            if q:
                where.append("instr(lower(data),lower(?))>0")
                params.append(str(q)[:150])
            if project:
                where.append("json_extract(data,'$.scope.project')=?")
                params.append(project)
            if group:
                if group in ('失效','使用记录','本次学习','有效'):
                    where.append({'失效':"(NOT json_extract(data,'$.active') OR NOT json_extract(data,'$.enabled'))",
                                  '使用记录':"json_extract(data,'$.uses')+json_extract(data,'$.corrections')>0",
                                  '本次学习':"json_extract(data,'$.workspace') IS NOT NULL",
                                  '有效':"json_extract(data,'$.active') AND json_extract(data,'$.enabled')"}[group])
                else:
                    where.append("json_extract(data,'$."+('grade' if group in GRADES else 'category')+"')=?")
                    params.append(group)
            suffix=' FROM latest'+(' WHERE '+' AND '.join(where) if where else '')
            count=db.execute('SELECT count(*)'+suffix,params).fetchone()[0]
            arr=[json.loads(s) for s, in db.execute('SELECT data'+suffix+" ORDER BY (json_extract(data,'$.workspace') IS NOT NULL) DESC, json_extract(data,'$.grade'), n DESC LIMIT ? OFFSET ?",params+[limit,limit*max(0,int(page))])]
            return dict(rows=arr,total=count,groups=CATEGORIES,grades=GRADES,root=str(self.root),
                        learning=not bool(db.execute("SELECT 1 FROM meta WHERE k='off'").fetchone()))

    def history(self,k):
        with self.open() as db:
            return [json.loads(row[0]) for row in db.execute('SELECT data FROM journal WHERE k=? ORDER BY v DESC',(k,))]

    def toggle(self,on):
        need(type(on)is bool)
        with self.open() as db:
            if on:
                db.execute("DELETE FROM meta WHERE k='off'")
            else:
                db.execute("INSERT OR REPLACE INTO meta VALUES('off','1')")

    def backups(self):
        return sorted((p.name for p in self.root.glob('*.case16') if re.fullmatch(r'\d{19}-[0-9a-f]{12}\.case16',p.name)),reverse=True)

    def backup(self,incremental=False):
        with self.open() as db:
            parents=self.backups() if incremental else []
            parent=parents[0] if parents else ''
            offset=0
            if parent:
                chain=self.read(parent)
                offset=len(chain['rows'])
                if db.execute('SELECT pin FROM journal WHERE n=?',(offset,)).fetchone()!=(chain['pin'],):
                    parent=''
                    offset=0
            rows=list(db.execute('SELECT n,data,pin FROM journal WHERE n>? ORDER BY n',(offset,)))
            data=dict(rows=rows,parent=parent,meta=list(db.execute('SELECT * FROM meta ORDER BY k')))
            name=str(time.time_ns())+'-'+stamp(data)[:12]+'.case16'
            stage=self.root/(name+'.tmp')
            with stage.open('x',encoding='utf8') as f:
                f.write(canonical(data))
                f.flush()
                os.fsync(f.fileno())
            stage.rename(self.root/name)
            return dict(name=name,path=str(self.root/name),changes=len(rows),parent=parent)

    def read(self,name):
        chain=[]
        seen=set()
        allowed=set(self.backups())
        while name:
            need(name in allowed and name not in seen,'缺少对应备份或增量前序')
            seen.add(name)
            file=self.root/name
            need(not file.is_symlink() and file.resolve().parent==self.root.resolve())
            x=json.loads(file.read_bytes())
            need(type(x) is dict and set(x)=={'rows','parent','meta'} and type(x['parent']) is str
                 and type(x['rows']) is list and type(x['meta']) is list)
            validate_meta(x['meta'])
            need(name.endswith('-'+stamp(x)[:12]+'.case16'),'备份内容损坏，请选用其他版本')
            chain.append(x)
            name=x['parent']
        need(chain)
        rows=[]
        pin=EMPTY
        counts=Counter()
        prior={}
        for x in reversed(chain):
            for n,text,h in x['rows']:
                item=json.loads(text)
                validate_case(item)
                need(type(n) is int and type(item.get('version')) is int and type(item.get('when')) is int
                     and type(item.get('change')) is str and text==canonical(item))
                old=prior.get(item['id'])
                if old and 'approved' not in old:
                    fixed=('source','scope','facts','grade','category','title','text','workspace','approved')
                    need(all(old.get(k)==item.get(k) for k in fixed),'同一经验的来源或适用范围已改变')
                if 'approved' in item:
                    src=item['source']
                    need(src['rule'] in prior and 0<src['version']<=prior[src['rule']]['version']
                         and item['id']==stamp(['feedback',src['rule'],item['scope']]),'反馈关联不完整')
                prior[item['id']]=item
                counts[item['id']]+=1
                need(n==len(rows)+1 and item['version']==counts[item['id']] and stamp([pin,item])==h)
                rows.append((n,item['id'],item['version'],text,h))
                pin=h
        return dict(rows=rows,pin=pin,meta=chain[0]['meta'])

    def restore(self,name):
        data=self.read(name)
        target=Library(self.root/('恢复-'+uuid.uuid4().hex[:12]))
        with target.open() as db:
            db.executemany('INSERT INTO journal VALUES(?,?,?,?,?)',data['rows'])
            # A backup cannot certify which bundled seed is installed.
            db.executemany('INSERT INTO meta VALUES(?,?)',[(k,v) for k,v in data['meta'] if k=='off'])
            for raw, in db.execute("SELECT data FROM latest WHERE json_extract(data,'$.workspace') IS NOT NULL").fetchall():
                obj=json.loads(raw)
                if obj['active']:
                    self.append(db,dict(obj,active=False),'恢复后须核对当前项目状态')
            need(db.execute('PRAGMA integrity_check').fetchone()==('ok',))
        return dict(root=str(target.root),total=target.listing()['total'])
