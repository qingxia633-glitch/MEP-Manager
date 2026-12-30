"""Diagnostic comparison of an operator's converted copy against a pinned DXF capture.

Contract, invariants, rejection and test matrix in EVIDENCE-KNOWLEDGE.md. Never
open a path mentioned inside a drawing or receipt. Matching is not authorization.
"""
from collections import Counter
from decimal import Decimal, localcontext
from math import isfinite
import re

from cad_dxf import Drawing, first
from dwelling_input import digest_file
from init_project import _regular
from socket_budget import require
from trial_convert import inspect_copy


_GROUPS = {
    "坐标": "10 11 12 13 14 15 16 17 18 20 21 22 23 24 25 26 27 28 30 31 32 33 34 35 36 37 38 39",
    "图层": "8",
    "颜色": "62 420 430 440",
    "文字": "1 3 7",
    "图块": "2 41 42 43 50 70 71",
    "投影": "67 410 210 220 230 60",
    "关系": "330 331 332 340 341 350 360",
    "属性": "2 6 8 48 60 62 70 370 420",
}
_CODES = {key: names.split() for key, names in _GROUPS.items()}


def _lines(db):
    """Visible top-level model lines only. Raw XYZ bounds, no unit conversion or rounding to budgets."""
    result = {}
    for h in db.entities:
        r = db.raw[h]
        if first(r, 0) != "LINE":
            continue
        keys = ("10", "20", "30", "11", "21", "31")
        require(all(len(r.get(k, ["0"] if k in ("30","31") else [])) == 1 for k in keys),
                "线段坐标不唯一")
        values = [Decimal(first(r, k, "0")) for k in keys]
        require(all(x.is_finite() and abs(x) < Decimal("1e30") for x in values), "线段坐标异常")
        result[h] = values
    return result


def _summary(db, lines):
    raw = db.raw.values()
    points = [p for v in lines.values() for p in (v[:3], v[3:])]
    bounds = [[str(min(axis)), str(max(axis))] for axis in zip(*points)] if points else None
    named = {v for k,v in db.defs.items() if not k.startswith("*")}
    nested = sum(1 for h, r in db.raw.items() if first(r, 0) == "INSERT" and db.owner(h) in named)
    ins = [r for r in raw if first(r, 0) == "INSERT"]
    return dict(units=db.header["$INSUNITS"], entities=len(db.raw),
                layers=db.counts["LAYER"], styles=db.counts["STYLE"],
                colours=sum("62" in r or "420" in r for r in raw),
                texts=sum(db.counts[x] for x in ("TEXT","MTEXT","ATTRIB")),
                inserts=len(ins), nested_in_named_blocks=nested,
                rotations=sum(Decimal(first(r,50,"0")) % 360 != 0 for r in ins),
                mirrored_xy=sum(Decimal(first(r,41,"1")) * Decimal(first(r,42,"1")) < 0 for r in ins),
                attributes=db.counts["ATTRIB"], leaders=db.counts["LEADER"] + db.counts["MULTILEADER"],
                decoded_arrows=sum(bool(record[3]) for record in db.decoded.values()),
                xrefs=sum(bool(int(first(r,70,"0")) & 12) for r in raw if first(r,0) == "BLOCK"),
                proxies=db.counts["ACAD_PROXY_ENTITY"], issues=len(db.issues),
                model_lines=len(lines), line_bounds=bounds)


_TEXT_CLASSES = {"TCH_MULTILEADER": ("TDbSymbMultiLeader","525"),
                 "TCH_TEXT": ("TDbText","526"), "TCH_MTEXT": ("TDbMText","537")}


def _ordered_records(path):
    """Drawing.raw groups the two streams of 310 together. Preserve the 92/93 boundary here."""
    with path.open("rb") as stream:
        record = []
        for code, value in zip(stream, stream, strict=True):
            code = code.strip()
            if code == b"0":
                if record:
                    yield record
                record = []
            if record or code == b"0" and value.strip() in (
                    b"SECTION", b"ENDSEC", b"CLASS", b"ACAD_PROXY_ENTITY"):
                record.append((code, value.strip()))
        if record:
            yield record


def _proxy_keys(path, db, *, decoded):
    # Never replace class IDs, alter graphics headers or try shifted data at guessed offsets.
    section = None
    tables = 0
    names, cpp, classes, result = Counter(), Counter(), {}, {}
    for record in _ordered_records(path):
        kind = record[0][1]
        def one(code):
            values = [v for k,v in record if k == code]
            return values[0].decode("ascii","replace") if len(values)==1 else ""
        if kind == b"SECTION":
            section = one(b"2")
            tables += section == "CLASSES"
        elif kind == b"ENDSEC":
            section = None
        elif kind == b"CLASS":
            name, native, app = one(b"1"), one(b"2"), one(b"3").strip('"').split("|")[0]
            if section != "CLASSES" or not name or not native:
                return {}, {}, ["类表结构异常"]
            names[name] += 1
            cpp[native] += 1
            classes[str(500 + len(classes))] = (name, native, app, one(b"281"))
        elif kind == b"ACAD_PROXY_ENTITY" and section in ("BLOCKS","ENTITIES"):
            code, h = one(b"91"), one(b"5")
            if code not in classes or h not in db.raw:
                continue
            name, native, app, flag = classes[code]
            if (name not in _TEXT_CLASSES or native != _TEXT_CLASSES[name][0] or app != "TCH_KERNAL"
                    or names[name] != 1 or cpp[native] != 1
                    or flag != "1" or one(b"90") != "498" or one(b"70") != "0"
                    or not one(b"8") or not db.owner(h) or len(set(db.raw[h].get("330",()))) != 1
                    or decoded and (code != _TEXT_CLASSES[name][1] or h not in db.decoded)):
                continue
            pairs = [(k,v) for k,v in record if k in (b"92",b"93",b"310")]
            try:
                pivot = next(i for i,(k,v) in enumerate(pairs) if k == b"93")
                size, n = int(one(b"92")), int(one(b"93"))
                if not pairs[0][0] == b"92" or n <= 0 or size < 0:
                    continue
                graphics = bytes.fromhex(b"".join(v for k,v in pairs[1:pivot]).decode("ascii"))
                data = bytes.fromhex(b"".join(v for k,v in pairs[pivot+1:]).decode("ascii"))
            except (StopIteration, ValueError):
                continue
            if len(graphics) != size or len(data) not in {(n+7)//8, n//8 + 1}:
                continue
            prefix = int.from_bytes(data, "big") >> (8*len(data)-n)
            result[h] = (name, db.owner(h), first(db.raw[h], 8), n, prefix)
    if tables != 1:
        return {}, {}, ["缺少唯一类表"]
    conflicts = sorted(k for counts in (names,cpp) for k,n in counts.items() if n > 1)
    accepted = {name:code for code,(name,native,app,flag) in classes.items()
                if name in _TEXT_CLASSES and native == _TEXT_CLASSES[name][0]
                and names[name] == cpp[native] == 1 and app == "TCH_KERNAL" and flag == "1"}
    return {h:v for h,v in result.items() if v[0] in accepted}, accepted, conflicts


def _proxy_review(reference, before, copy, after):
    old, previous, a = _proxy_keys(reference, before, decoded=True)
    new, current, b = _proxy_keys(copy, after, decoded=False)
    matches = sorted(h for h, data in old.items() if data == new.get(h))
    arrows = [h for h in matches if before.decoded[h][3]]
    return dict(reference_classes=previous, converted_classes=current,
                reference_conflicts=a, converted_conflicts=b,
                source_candidates=len(old), converted_candidates=len(new),
                same_payload_labels=len(matches), same_payload_arrows=len(arrows),
                examples=arrows[:5], binding=None)


def _squared(v):
    with localcontext() as ctx:
        ctx.prec = 80
        return sum((x-y)**2 for x, y in zip(v[:3], v[3:]))


def compare(dwg, copy, receipt, reference, reference_sha256):
    problem = "原图、转换副本或来源对照不一致，请重新核实"
    for path, suffix in ((dwg, ".dwg"), (copy, ".dxf"), (reference, ".dxf")):
        _regular(path)
        require(path.suffix.lower() == suffix and 0 < path.stat().st_size <= 512 * 1024**2, problem)
    require(type(receipt) is dict and set(receipt) == set("source original version created converter copy inspect".split())
            and type(receipt["converter"]) is str and receipt["converter"].strip()
            and type(receipt["created"]) in (int, float) and isfinite(receipt["created"])
            and receipt["source"] == dwg.name and receipt["copy"] == copy.name
            and receipt["original"] == digest_file(dwg) and reference_sha256 == digest_file(reference)
            and type(receipt["inspect"]) is dict and re.fullmatch("AC[0-9]{4}", receipt["version"]), problem)
    with dwg.open("rb") as stream:
        require(stream.read(6) == receipt["version"].encode(), problem)
    check = inspect_copy(copy)
    # Older receipts omit secondary diagnostics. Never accept missing primary checks or new claims.
    legacy = set("sha256 layer blocks geometry texts colour_fields proxy source_equivalence quantity".split())
    recorded = receipt["inspect"]
    require(set(recorded) in (legacy, set(check)) and
            all(type(check[k]) is type(v) and check[k] == v for k, v in recorded.items()), problem)

    before = Drawing(reference, reference_sha256, allow_cm=True)
    after = Drawing(copy, check["sha256"], allow_cm=True)
    old, new = _lines(before), _lines(after)
    same_units = before.header["$INSUNITS"] == after.header["$INSUNITS"] != "0"
    differences = Counter({"单位":int(not same_units)})
    examples = {}
    def mark(name, h):
        differences[name] += 1
        if len(examples.setdefault(name, [])) < 5:
            examples[name].append(h)

    raw_xyz_equal = raw_squared_equal = same_lines = 0
    for h in sorted(before.raw.keys() | after.raw.keys()):
        a, b = before.raw.get(h), after.raw.get(h)
        if not a or not b:
            mark("仅对照件" if a else "仅转换件", h)
            continue
        if first(a, 0) != first(b, 0) or before.owner(h) != after.owner(h):
            mark("身份", h)
            continue
        if a != b:
            mark("对象记录", h)
            for label, codes in _CODES.items():
                if any(a.get(code) != b.get(code) for code in codes):
                    mark(label, h)
            if first(a, 0) in ("LEADER", "MULTILEADER") or (
                    h in before.decoded and before.decoded[h][3] or h in after.decoded and after.decoded[h][3]):
                mark("引线记录", h)
        if h in old and h in new:
            raw_xyz_equal += old[h] == new[h]
            equal = _squared(old[h]) == _squared(new[h])
            raw_squared_equal += equal
            if not equal:
                mark("原生长度平方", h)
            if same_units:
                same_lines += old[h] == new[h]
            else:
                mark("单位待核直线", h)
        elif h in old or h in new:
            mark("未对比直线", h)

    proxies = _proxy_review(reference, before, copy, after)
    require(receipt["original"] == digest_file(dwg) and digest_file(copy) == check["sha256"]
            and reference_sha256 == digest_file(reference), problem)
    return dict(version="conversion-check/1", channel="DWG转换副本", original=receipt["original"],
                converted=check["sha256"], reference=reference_sha256, differences=dict(differences),
                raw_xyz_equal=raw_xyz_equal, raw_squared_equal=raw_squared_equal, proxy_review=proxies,
                examples=examples, same_lines=same_lines, before=_summary(before, old), after=_summary(after, new),
                state="需核图", eligible=False, source_equivalence=None, quantity=None,
                warning="同号同类型同父记录仅用于差异定位，不沿用原实体。属性继承、外参和原图等价性须独立核验")
