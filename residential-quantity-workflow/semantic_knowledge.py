"""SQLite notebook for local, reference-only review history. No quantity or approval API."""
from contextlib import contextmanager
from pathlib import Path
from datetime import date, datetime, timezone
import json
import sqlite3
from semantic_candidates import replay_source, validate_row

LEVELS={"项目计量规则":("project","revision"),"设计说明":("project","revision"),
        "图例及符号":("project","revision"),"用户确认经验":("project",),"通用计算":(), "企业预算":(), "项目":("project",), "楼栋":("project","building"),
        "楼层":("project","building","floor"), "户型":("project","building","layout"),
        "回路":("project","building","floor","dwelling","circuit"),
        "设备及区段":("project","building","floor","dwelling"), "历史经验":("project",)}


def _check(ok):
    if not ok:
        raise ValueError("核图经验需具备原文、同类适用对象、有效范围及记录人，请逐项核对")


def _text(v):
    return type(v) is str and bool(v.strip())


def _now():
    return datetime.now(timezone.utc).isoformat()


def _encode(value):
    return json.dumps(value,ensure_ascii=False,allow_nan=False)


def _active(record):
    today=date.today().isoformat()
    return (record["status"]=="有效" and record["effective"]<=today and
            (not record["expires"] or today<record["expires"]))


def _validate_entry(r):
    """Reparse source text, reconstruct targets and reject any persistent grant or extra field."""
    fields=set("scope project context topic content conditions exceptions reviewer basis targets status "
               "approval version created effective expires conflict withdrawal recalculations".split())
    _check(type(r) is dict and type(r.get("version")) is int and r["version"]>=1)
    if r["version"]>1:
        fields.add("parent")
        _check(type(r.get("parent")) is int and r["parent"]>0)
    _check(set(r)==fields and r["approval"]=="未批准，仅供核图" and
           r["conflict"]=="出现不同意见时并列，须独立复核" and
           all(_text(r[k]) for k in ("scope","reviewer","conditions","exceptions","content","created","effective")))
    _check(r["scope"] in LEVELS and type(r["basis"]) is list and r["basis"])
    rows=[replay_source(s) for s in r["basis"]]
    origins=r["basis"]
    context=origins[0]["scope"]
    _check(r["project"]==context["project"] and r["context"]==context and
           all(_text(context.get(k)) for k in LEVELS[r["scope"]]))
    _check(all(s["scope"]==context and s["sha256"]==origins[0]["sha256"] for s in origins))
    _check(len({tuple(s["native_reference"]) for s in origins})==len(origins))
    _check(r["targets"]==[row["key"] for row in rows] and all(row["topic"]==r["topic"] for row in rows))
    _check(datetime.fromisoformat(r["created"]).tzinfo is not None)
    start=date.fromisoformat(r["effective"])
    _check(start.isoformat()==r["effective"] and (r["expires"] is None or
           _text(r["expires"]) and date.fromisoformat(r["expires"]).isoformat()==r["expires"]
           and r["expires"]>r["effective"]))
    _check(r["status"] in ("有效","已撤销","已替代") and
           (r["withdrawal"] is None)==(r["status"]=="有效") and type(r["recalculations"]) is list)
    for event in r["recalculations"]+([] if r["withdrawal"] is None else [r["withdrawal"]]):
        names={"time","reviewer"} if event is r["withdrawal"] else {"time","reviewer","reference"}
        _check(type(event) is dict and set(event)==names and all(_text(v) for v in event.values())
               and datetime.fromisoformat(event["time"]).tzinfo is not None)
    return r


class Knowledge:
    def __init__(self,path):
        self.path=Path(path)
        _check(not self.path.is_symlink())
        with self._open() as db:
            db.execute("CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY, entry TEXT NOT NULL)")

    @contextmanager
    def _open(self):
        db=sqlite3.connect(self.path)
        try:
            db.execute("PRAGMA trusted_schema=OFF")
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def _records(db):
        pairs=db.execute("SELECT id,entry FROM notes ORDER BY id DESC")
        notes={i:_validate_entry(json.loads(text)) for i,text in pairs}
        replaced=set()
        for i,row in notes.items():
            if row["version"]==1:
                continue
            parent=row["parent"]
            _check(parent<i and parent in notes and parent not in replaced)
            old=notes[parent]
            _check(old["version"]+1==row["version"] and old["status"]=="已替代" and
                   all(old[k]==row[k] for k in ("basis","scope","effective","expires","conditions","exceptions")))
            replaced.add(parent)
        _check(replaced=={i for i,row in notes.items() if row["status"]=="已替代"})
        return notes

    def history(self):
        with self._open() as db:
            records=[dict(r,id=k) for k,r in self._records(db).items()]
        for r in records:
            if r["status"]=="有效" and not _active(r):
                r["status"]="未生效或过期"
        return records

    @staticmethod
    def _insert(db,r):
        return db.execute("INSERT INTO notes(entry) VALUES(?)",(_encode(_validate_entry(r)),)).lastrowid

    def confirm(self,rows,content,reviewer):
        return self.record(rows,content,reviewer,level="历史经验",conditions="仅供同类问题复核",
                           exceptions="不同来源、适用条件变化须另核")

    def record(self,rows,content,reviewer,*,level,conditions,exceptions,effective=None,expires=None):
        """Register source-backed guidance. A scope label can never grant approval."""
        _check(type(rows) is list and rows and level in LEVELS and
               all(_text(s) for s in (content,reviewer,conditions,exceptions)))
        origins=[validate_row(r) for r in rows]
        context=origins[0]["scope"]
        start=date.today() if effective is None else date.fromisoformat(effective)
        until=date.fromisoformat(expires) if expires is not None else None
        _check(not until or until>start)
        entry=dict(scope=level,project=context["project"],context=context,topic=rows[0]["topic"],
                   content=content,conditions=conditions,exceptions=exceptions,reviewer=reviewer,
                   basis=origins,targets=[r["key"] for r in rows],status="有效",approval="未批准，仅供核图",
                   version=1,created=_now(),effective=start.isoformat(),expires=until.isoformat() if until else None,
                   conflict="出现不同意见时并列，须独立复核",withdrawal=None,recalculations=[])
        with self._open() as db:
            return self._insert(db,entry)

    def suggest(self,row):
        source=validate_row(row)
        context=source["scope"]
        seen=set()
        results=[]
        for r in self.history():
            if not _active(r) or r["topic"]!=row["topic"]:
                continue
            level=r["scope"]
            exact=row["key"] in r["targets"]
            if r["project"]!=context["project"]:
                reason="跨项目，仅供参考"
            elif any(context.get(k)!=r["context"][k] for k in LEVELS[level]) or (level=="设备及区段" and not exact):
                reason="超出原适用范围"
            elif source["sha256"]!=r["basis"][0]["sha256"] or context!=r["context"]:
                reason="来源或使用范围变化，请重核"
            else:
                reason="原对象" if exact else "同类问题，非原对象"
            key=(r["project"],level,r["content"],r["conditions"],r["exceptions"],reason)
            if key in seen:
                continue
            seen.add(key)
            results.append(dict(r,reason=reason+"，须核对例外和条件，禁止自动计量"))
        if len({r["content"] for r in results})>1:
            for r in results:
                r["reason"]="存在冲突，请逐项核实。"+r["reason"]
        return results

    def impact(self,rid):
        matches=[r for r in self.history() if r["id"]==rid]
        _check(type(rid) is int and len(matches)==1)
        return matches[0]["targets"]

    @staticmethod
    def _current(db,rid,reviewer):
        _check(type(rid) is int and _text(reviewer))
        db.execute("BEGIN IMMEDIATE")
        r=Knowledge._records(db).get(rid)
        _check(r and _active(r))
        return r

    def revoke(self,rid,reviewer):
        self._close(rid,reviewer,None)

    def replace(self,rid,content,reviewer):
        _check(_text(content))
        return self._close(rid,reviewer,content)

    def _close(self,rid,reviewer,content):
        with self._open() as db:
            r=self._current(db,rid,reviewer)
            r.update(status="已替代" if content else "已撤销",withdrawal=dict(time=_now(),reviewer=reviewer))
            db.execute("UPDATE notes SET entry=? WHERE id=?",(_encode(r),rid))
            if content:
                r.update(status="有效",withdrawal=None,parent=rid,created=_now(),version=r["version"]+1,
                         content=content,reviewer=reviewer,recalculations=[])
                return self._insert(db,r)

    def recalculated(self,rid,reference,reviewer):
        """Record a human-supplied reference, never a certificate of successful computation."""
        _check(_text(reference))
        with self._open() as db:
            r=self._current(db,rid,reviewer)
            r["recalculations"].append(dict(time=_now(),reviewer=reviewer,reference=reference))
            db.execute("UPDATE notes SET entry=? WHERE id=?",(_encode(r),rid))
