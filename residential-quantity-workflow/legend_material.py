"""Typed drawing observations. Counts describe notation, not physical routes or grants."""
import re
import unicodedata


def drawing_text(text):
    def char(match):
        n=int(match[1],16)
        return "\ufffd" if 0xd800<=n<=0xdfff else chr(n)
    s=re.sub(r"\\U\+([0-9A-Fa-f]{4})",char,text)
    s=re.sub(r"\\[fFHhWwCTQ][^;{}\\]*;","",s)
    s=re.sub(r"\\[P~]"," ",s).replace("{","").replace("}","")
    return unicodedata.normalize("NFKC",s).upper().replace("×","X").replace("%%C","Φ")


_STAGE=(("reuse",r"利旧|利用原|原.{0,12}利用|沿用|移位"),
        ("excluded",r"范围外|合同外|不在本|不属|非本|不含|不计|另行|另做|负责|仅示意|另计|甲供|由.+(?:施工|实施)|拆除|自理|另包|另计|仅示意"),
        ("future",r"后期|暂缓|暂不|以后|远期|二期|下期|交房后|待施工"),
        ("existing",r"已预留|原有|既有|保留"),
        ("cancelled",r"取消|废除|作废|删去|删除"))
_NEG=(r"(?:不(?:需要|需|再|得|作|做|设|予|用|必|应|允许|宜|准|进行|负责|包括)?"
      r"|无须|无需|毋须|免做?|无|非|未|禁止?|严禁|删除|取消原?|不再设置)")
_RESERVE=r"预留空管|预留|空管|备用"
_WIRING=r"穿(?:入|设)?(?:[ΦØ]?\d+(?:\.\d+)?)?(?:电源线|电线|新线|导线|铁丝|引线|钢丝|带线|线|BV|电缆)"
_NO_WIRE=_NEG+r"(?:再|另)?"+_WIRING
_HOLD=r"变更|改为|改用|改成|待定|另详|或|除.+外|如|若|需要时|条件|视情况|按需|必要时|可能|是否|与否|[?]|时预留|确认后|确定|指定部位|方可"
# Affirmatives must have a bounded subject and predicate. Unconsumed scope is not permission.
_SIMPLE=re.compile(r"(?:本次|只|仅|本期|应|需|空调|天花室内机|配电箱|接线盒|管|导线|回路)*"
                   r"(?:预留|空管)(?:空管|管|套管|导线|线|电缆|接线盒|回路|(?:插座|设备)?位置)?"
                   r"(?:并|同时|内|,|本次)*(?:(?:"+_NO_WIRE+"|"+_WIRING+r")(?:线)?)?")


def scope_restricted(text):
    return any(re.search(expr,text) for _,expr in _STAGE)


def reservation(text):
    raw=drawing_text(text)
    s=re.sub(r"\s+","",raw)
    stages=[key for key,expr in _STAGE if re.search(expr,s)]
    stage=stages[0] if len(stages)==1 else "mixed" if stages else None
    mentions=re.findall(_RESERVE,s)
    scope=bool(re.search(r"不安装|不施工|不实施|停工|未安装|不设|不敷|不装|变更|改为|改用|不计|不取消",s))
    no_wire=re.search(_NO_WIRE,s)
    yes_wire=re.findall(_WIRING,re.sub(_NO_WIRE,"",s))
    pilot=any(re.search("铁丝|引线|钢丝|带线",v) for v in yes_wire)
    power=any(re.search("电源|电线|BV|电缆",v) for v in yes_wire)
    wiring=("conflict" if power and pilot or no_wire and yes_wire else
            "none" if no_wire else "pilot" if pilot else "power" if power else
            "specified" if yes_wire else None)
    target=None
    for k,expr in (("position","位置|孔洞|孔位"),("junction","接线盒|底盒"),
                   ("circuit","预留回路|备用回路|回路预留"),
                   ("wire","预留(?:导线|线|电缆)|导线预留"),
                   ("pipe","预留管|空管|敷管|埋管|管预留")):
        if re.search(expr,s):
            target=k
            break
    if target is None and _PIPE.search(raw):
        target="pipe"
    neg=re.search(_NEG+r"(?:预留|留?空管|备用)|(?:预留|空管|备用)(?:空管|管|做法|回路|导线|接线盒)?(?:作)?(?:取消|作废|删去)",s)
    compound=re.search(_NEG+r"(?:再|予)?(?:"+_NEG+r"|利旧|保留|移位|作废)",s)
    contradictory=(len(mentions)>1 or "空管" in s and (power or wiring=="specified")
                   or wiring=="conflict" or re.search(r"新装|新敷|本次安装|本次施工",s) and
                   (mentions or stage) or re.search(r"改为|改用|变更|预留管及",s))
    observed=bool(mentions or wiring or stage or scope)
    if not observed:
        status="absent"
    elif contradictory:
        status="conflict"
        target=wiring=None
    elif compound or re.search(_HOLD,s):
        status="conditional" if not compound else "unknown"
        wiring=stage=None
    elif neg:
        status="negative"
    elif stage or scope or not mentions:
        status="unknown"
    elif "备用" in s:
        status="spare"
    else:
        phrase=re.sub(r"[\s。]|CC|WC|FC","",_PIPE.sub("",raw))
        status="positive" if _SIMPLE.fullmatch(phrase) else "unknown"
    if stage in ("cancelled","excluded","future","mixed") or (
            yes_wire and re.search(_NEG,s) and not no_wire):
        wiring=None
    return dict(observed=observed,status=status,stage=stage,target=target,wiring=wiring,
                empty_pipe=True if "空管" in s and status=="positive" else None,
                installed=None,applicability=None)


_NUM=r"[1-9][0-9]{0,5}|[一二两三四五六七八九]?十[一二三四五六七八九]?|[一二两三四五六七八九]"
_MULT=rf"(?P<n>{_NUM})\s*(?P<op>[X*根支套组条]?)\s*"
_FRONT=rf"(?<![A-Z0-9.])(?:{_MULT})?(?P<open>\(\s*)?"
_TOTAL=r"(?:共\s*计|合\s*计|总\s*计|总\s*共|共|总数|数量|根数)\s*:?\s*"
_PIPE=re.compile(_FRONT+r"(?P<model>PVC|RPE|JDG|PC|SC)\s*[-ΦØ]?\s*"
                 r"(?P<size>[1-9][0-9]{0,3})(?:\s*(?:MM|毫米))?(?![.0-9A-WYZ])"
                 rf"(?:\s*[,:]?\s*(?:[X*]\s*(?P<x>{_NUM})(?![\d.])(?:\s*[根支])?|"
                 rf"(?:{_TOTAL})?(?P<after>{_NUM})\s*[根支](?!\s*(?:PVC|RPE|JDG|PC|SC))|"
                 rf"\(\s*(?:{_TOTAL})?(?P<post>{_NUM})\s*[根支]\s*\)))?")
_MODEL=r"(?:(?:WDZ[A-D]?N?|NH|ZR)-)?(?:BYJ|BVR|BV|RVV|RYJS|RVS|YJY|YJV)"
_CORE=r"([1-9][0-9]{0,5})\s*[X*]\s*([0-9]+(?:\.[0-9]+)?)(?![\d.])"
_WIRE=re.compile(r"(?<![A-Z0-9]-)"+_FRONT+rf"(?P<model>{_MODEL})(?![A-Z])"
                 rf"(?:[-\s]*{_CORE}(?P<more>(?:\s*\+\s*{_CORE})*))?")
_LAYING=re.compile(r"(?<![A-Z0-9])(?:CC|FC|WC|WS|CT|CE|SCE|WE|F|BE|BC)(?![A-Z0-9])")
_CIRCUIT=re.compile(r"(?<![A-Z0-9])((?:W[A-Z]{0,3}|LA|AL|LP)[-]?[1-9]\d*)(?![A-Z0-9])")


def _number(value):
    if not value:
        return None
    if value.isascii():
        return int(value)
    if "十" in value:
        a,b=value.split("十")
        return (_number(a) or 1)*10+(_number(b) or 0)
    return "一二三四五六七八九".index(value.replace("两","二"))+1


def _copies(match):
    start,stop=match.span()
    prefix=match.string[:start].rstrip()
    suffix=match.string[stop:].lstrip()
    if (re.search(r"^(?:-|\+)$|[X*]$|若干$|多根$|[0-9.]\s*根$|[0-9.][一二三四五六七八九十]$",prefix)
            or (match["open"] and not suffix.startswith(")"))
            or re.match(r"/\d|[X*]|或|若干",suffix)):
        return None
    multiplier=_number(match["n"])
    if match.re==_PIPE:
        post=_number(match["x"] or match["after"] or match["post"])
        # A trailing number may introduce a different object, dimension or range.
        if post and suffix and not re.match(r"[,;:、。()+/]|^(?:CC|FC|WC)(?![A-Z])|^(?:管道|导管|套管|管)(?:$|[,;。])",suffix):
            return None
        if multiplier and re.search(r"[0-9一二三四五六七八九十两]\s*(?:[、~–—-]|至|到)\s*$",prefix):
            return None
        if post and multiplier:
            return None
        return post or multiplier or 1
    return multiplier or 1


def _groups(s,terms):
    groups=[]
    for match in re.finditer(rf"(?<![A-Z0-9.])({_NUM})\s*[X*组套]?\s*\(([^()]*)\)",s):
        if any(t["span"][0]<match.start()<t["span"][1] for t in terms):
            continue
        included=[i for i,t in enumerate(terms) if match.start()<=t["span"][0]<match.end()]
        if not included:
            continue
        complex_group=len(included)!=1 or terms[included[0]]["span"][0]!=match.start()
        groups.append(dict(multiplier=_number(match[1]),span=list(match.span()),terms=included,
                           scope="review" if complex_group else "single"))
        if complex_group:
            for i in included:
                t=terms[i]
                if "groups" in t:
                    t.update(groups=None,cable_count=None)
                else:
                    t["count"]=None
    return groups


def _allocations(s):
    for m in re.finditer(rf"(预留|备用)\s*({_NUM})\s*根|({_NUM})\s*根\s*(预留|备用)|({_NUM})用({_NUM})备",s):
        yield dict(action=m[1] or m[4] or "备用",count=_number(m[2] or m[3] or m[6]),
                   used=_number(m[5]),span=list(m.span()),route=None)


def _quantity_context(s, pipes, wires, allocations, reference, circuits):
    """Observe scoped quantities separately. Never distribute them to physical routes."""
    scoped=[]
    if not pipes:
        return scoped,False
    compact=re.sub(r"\s+","",s)
    for basis,pattern in (("segment","每(?:一)?段"),("circuit","每(?:个)?回路"),
                          ("wire_per_pipe","每(?:根)?管(?:内)?(?:穿入?|敷设)?")):
        for m in re.finditer(rf"{pattern}({_NUM})根",compact):
            scoped.append(dict(basis=basis,count=_number(m[1])))
    # A matched diameter alone must not hide an unparsed amount or contradictory qualifier.
    rest=list(s)
    for term in pipes+wires+allocations:
        a,b=term["span"]
        rest[a:b]=" "*(b-a)
    residual=re.sub(r"\s+","","".join(rest)).replace("共穿","穿")
    # Prefix totals are outside the match span.
    if len(pipes)==1 and re.search(rf"{_TOTAL}(?:{_NUM})[根支](?:PVC|RPE|JDG|PC|SC)",compact):
        residual=re.sub(_TOTAL,"",residual,count=1)
    ambiguous=bool(
        reference or scoped or
        re.search(r"(?:[0-9一二两三四五六七八九十])[—–~-](?:[0-9一二两三四五六七八九十]+)[根支]|[X*][0-9]+(?:毫米|MM)",compact) or s.count("(")!=s.count(")") or
        re.search(r"或|若干|待定|另定|除外|变更|改为|改用|取消|作废|删除|不计|不超过|不少于|"
                  r"上限|下限|以上|以下|以内|约|至少|最多|按需|各|每|[?]|/[段管户组套根层]|/回路|"
                  r"仅|局部|另有|另设|另增|[<>≤≥]|零[根支]|[两二三四五六七八九十0-9][段路]",compact) or
        re.search(r"(?:根|支)(?:[\u4e00-\u9fff]{0,6}(?:线|电缆)|BV|BYJ)",compact) or
        re.search(r"(?<![穿])(?:不|非|无须|无需|未|禁)(?!穿线|预留)",residual) or
        re.search(rf"{_TOTAL}|(?:{_NUM}|[0-9.])[根支条套组芯米M]|[0-9.]\s*[X*]|[~至—]|[+-]?\d+(?:\.\d+)?\)?$",_CIRCUIT.sub("",residual))
        or re.match(r"^[-+]",compact)
        or (len(pipes)>1 and (re.search(_TOTAL,compact) or "/" in compact))
        or (allocations and any(p["count"]==1 and not p["explicit_count"] for p in pipes))
        or (len(_CIRCUIT.findall(s))>1 or compact.count("段")>1)
        or (circuits and "共穿" not in compact))
    if ambiguous:
        for pipe in pipes:
            pipe["count"]=None
    return scoped,ambiguous or bool(circuits)


def material(text):
    s=drawing_text(text)
    wires=[]
    pipes=[]
    uncertain=bool(re.search(r"或|若干|待定|(?:改为|改用)|[0-9.]\s*[X*]\s*$",s) or
                   s.count("(")!=s.count(")"))
    # Mask recognized row labels before scanning. Other hyphenated model prefixes stay intact.
    stream=_CIRCUIT.sub(lambda m:" "*len(m[0]),s)
    masked=list(stream)
    for m in _WIRE.finditer(stream):
        masked[m.start():m.end()]=" "*len(m[0])
        model=m["model"]
        groups=_copies(m)
        count=_number(m[5])
        more=[dict(count=int(n),section=v) for n,v in re.findall(_CORE,m["more"] or "")]
        cable=model.endswith(("YJV","YJY","RVV"))
        wires.append(dict(model=model,count=count,section=m[6],groups=groups,additional=more,
                          cable_count=groups if cable else None,kind="cable" if cable else "wire_group",
                          notation=m[0],span=list(m.span()),physical_bundle=None))
        uncertain |= not count or not groups or not (m[6] and m[6].strip("0."))
    for m in _PIPE.finditer("".join(masked)):
        sets=_number(m["n"]) if m["op"] in ("组","套") else None
        count=None if sets else _copies(m)
        pipes.append(dict(model=m["model"],sets=sets,diameter=m["size"],count=count,notation=m[0],
                          explicit_count=bool(m["n"] or m["x"] or m["after"] or m["post"]),
                          span=list(m.span()),axis=None,physical_route=None,shared=None))
        uncertain |= count is None
    # Do not swallow an invalid scale, then default to one pipe.
    if len(re.findall(r"(?:PVC|RPE|JDG|PC|SC)\s*[-ΦØ]?\s*\d+",s))>len(pipes):
        uncertain=True
    state=reservation(text)
    circuits=[_number(v) for v in re.findall(rf"({_NUM})\s*个?回路",stream)]
    allocations=[] if re.search(_NEG,re.sub(_NO_WIRE,"",s)) or state["stage"] else list(_allocations(s))
    groups=_groups(s,wires+pipes)
    uncertain |= any(g["scope"]=="review" for g in groups)
    if allocations or (len(pipes)>1 and state["observed"]):
        state.update(status="conflict" if state["status"]=="conflict" else "unknown",
                     observed=True,wiring=None,target=None,empty_pipe=None)
        uncertain=True
    if re.search(r"\d\s*[~至或]\s*\d|(?:^|[^0-9])0\s*根|\.\d+\s*根|各穿|每根",s):
        uncertain=True
        for pipe in pipes:
            pipe["count"]=None
    reference=bool(re.search("余同|同上|同前|详见",re.sub(r"\s+","",s)))
    scoped,hold=_quantity_context(s,pipes,wires,allocations,reference,circuits)
    uncertain |= hold or len(pipes)>1 or len(wires)>1
    # Keep the compact v1 shape for unit terms only. Do not project an uncertain count as one.
    legacy_wires=[]
    for w in wires:
        item={k:w[k] for k in ("model","count","section")}
        if w["groups"]!=1 or w["additional"]:
            item.update(groups=w["groups"],additional=w["additional"])
        legacy_wires.append(item)
    return dict(raw=text,normalized=s,
                wires=legacy_wires,
                conduits=[{k:p[k] for k in ("model","diameter","count") if k!="count" or p[k]!=1}
                          for p in pipes],
                circuits=_CIRCUIT.findall(s),laying=_LAYING.findall(s),
                reserved={"positive":True,"negative":False}.get(state["status"]),
                circuit_counts=circuits,allocations=allocations,groups=groups,scoped_counts=scoped,
                reservation=state,wire_terms=wires,pipe_terms=pipes,reference_required=reference,
                uncertain=uncertain or reference or state["status"] in ("unknown","conditional","conflict"),
                multiple=len(wires)>1 or len(pipes)>1,eligible=False,review_required=True)
