"""Isolated panel-to-lamp budget. Facts come only from independently installed records."""
from decimal import Decimal as D, localcontext
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
import re
from unicodedata import normalize

from branch_segment_laying import pipe_state
from budget import panel_wire_reserve
from design_budget import exact, total
from dwelling_inventory import require
from route_intervals import authority_bytes, key_of
from slab_sources import decode, handle, native_objects, text
from electrical_topology import electrical_relations
from interval_geometry import Segment

REVIEWS = Path(__file__).resolve().with_name("reviewed-panel-outgoing")
ROLES = ("index", "service", "installation", "face", "entry", "path", "contract", "schedule", "combination")


def shape(obj, fields):
    require(type(obj) is dict and set(obj) == set(fields.split()), "unexpected panel record shape")


def digest(s):
    return isinstance(s, str) and re.fullmatch("[a-f0-9]{64}", s)


def assigned_id(label):
    return (text(label) and label==label.strip() and any(c.isalnum() for c in label)
            and label.casefold() not in {"unknown","unresolved","unset","none","null","tbd","n/a",
                                         "pending","未确认","未知","待定","待核","未决"})


def identity(item):
    shape(item, "project_id snapshot drawing_id space parent_path owner handle")
    require(digest(item["snapshot"]) and item["space"] == "ModelSpace" and item["parent_path"] == []
            and handle(item["owner"]) != handle(item["handle"]), "invalid plan object")
    return dict(item, owner=handle(item["owner"]), handle=handle(item["handle"]))


def ids(items):
    require(isinstance(items, list), "expected member list")
    keys = [(i["snapshot"], handle(i["handle"])) for i in items]
    require(len(keys) == len(set(keys)), "repeated native member")
    return sorted(key_of(identity(i)) for i in items)


def capture_check(binding, sources, layout, survey, project):
    """Reconcile the selected roles with both the raw survey and the system capture."""
    panel = binding["panel"]["identity"]
    system = binding["row"]["identity"]
    roles = native_objects(survey,project,panel)[1][0]
    plan = sources.capture(layout["plan_capture"],panel["snapshot"])
    cap = sources.capture(layout["system_capture"],system["snapshot"])
    for doc in (plan,cap):
        occupied = set()
        for key,obj in doc["objects"].items():
            require(key==obj["h"], "incorrect capture key")
            for item in [obj,*obj.get("attributes",[])]:
                h = handle(item["h"])
                require(h not in occupied and h!=handle(item["owner"])
                        and (item is obj or item["owner"]==key), "duplicate or misowned capture entity")
                occupied.add(h)
        require(all(doc["objects"][k]==v for k,v in doc["frames"].items()), "ambiguous frame projection")
    fields = binding["row"]["fields"]
    selected = [system["configuration"],system["frame"],system["handle"],binding["row"]["graphic"],
                fields["purpose"]["source"]["handle"],fields["model"]["source"]["handle"]]
    if system["snapshot"]==panel["snapshot"]:
        require(all(handle(k) not in roles and plan["objects"].get(k)==cap["objects"][k] for k in selected),
                "source reused in plan or missing from joint capture")
    for k in selected:
        obj = cap["objects"][k]
        require(not obj.get("hidden") and not obj.get("invisible"), "invisible system role")
    anchor = dwelling_anchor(binding)
    label, = (r for r in survey["label_instances"] if r["h"]==anchor["path"][-1])
    chain = [survey["root_insert"],*survey["control_transforms"],label]
    require(key_of(anchor["source"])==key_of(chain), "type selection differs from survey")
    for r in chain:
        ins = plan["objects"][r["h"]]
        require(ins["type"]=="INSERT" and ins["owner"]==r["owner"] and ins["definition"]==r["btr"]
                and ins["name"]==r["name"] and ins["insert"]==r["p"] and not ins.get("invisible")
                and [ins.get(ax+"scale",1) for ax in "xyz"]==r["s"] and not ins.get("rotation",0),
                "different placement in native capture")
    tag, = (a for a in ins["attributes"] if a["tag"]=="DPT.TYP.")
    require(not tag["flags"] & 1 and not tag.get("invisible")
            and dict(k=tag["tag"],v=tag["text"],h=tag["h"],owner=tag["owner"]) in label["at"],
            "unconfirmed dwelling attribute")


def dwelling_anchor(binding):
    anchor, = (s["value"] for s in binding["selection_evidence"]
               if isinstance(s["value"],dict) and "source" in s["value"] and "path" in s["value"])
    return anchor


def subject_of(base, binding, target):
    ids([r["identity"] for r in base["rows"]])
    row, = (r for r in base["rows"] if identity(r["identity"]) == identity(target))
    route = row["identity"]
    fields = row["system_fields"]
    system = binding["row"]["identity"]
    scope = base["scope"]
    require(binding["configuration_status"] in ("candidate", "design_index_bound")
            and not binding["unverified_observation_sources"]
            and system["building"] == scope["building"] and digest(system["snapshot"])
            and key_of(fields) == key_of(binding["row"]["fields"])
            and all(fields[k]["row"] == system for k in (
                "configuration","circuit","purpose","model","section_mm2","conductor_count")),
            "conflicting panel or system source")
    panel = binding["panel"]["identity"]
    ends = {}
    for name in ("start", "end"):
        endpoint = row["endpoints"][name]
        device, = endpoint["devices"]
        require(endpoint["status"] == "observed", "missing panel path endpoint")
        ends[name] = device
    side, = (k for k,v in ends.items() if v["kind"] == "panel")
    lamp = ends["end" if side == "start" else "start"]
    require(ends[side]["identity"] == panel and lamp["kind"] == "ordinary_lamp", "wrong box or lamp")
    native = [route, panel, lamp["identity"]]
    ids(native)
    require(all(i == dict(scope["identity"],handle=i["handle"],owner=i["owner"])
                and handle(i["owner"]) == handle(route["owner"]) for i in native),
            "foreign instance")
    anchor = dwelling_anchor(binding)
    path = anchor["path"]
    require(path and [i["h"] for i in anchor["source"]] == path, "foreign dwelling path")
    attr, = (i for i in anchor["source"][-1]["at"] if i["k"] == "DPT.TYP.")
    require(not attr.get("hidden") and not attr.get("invisible") and not attr.get("flags",0) & 1 and attr["owner"] == path[-1] and attr["v"] == anchor["value"] and text(attr["v"]),
            "different dwelling label")
    # An INSERT owns its ATTRIBs. An enclosing block definition owns the next INSERT.
    owner = route["owner"]
    objects = [owner] + [i["handle"] for i in native]
    for a in binding["panel"]["attributes"]:
        require(a["owner"]==panel["handle"], "foreign panel attribute")
        objects.append(a["h"])
    names = []
    point = [0,0,0]
    for item in anchor["source"]:
        require(item["t"]=="INSERT" and item["hidden"] is False and item["owner"]==owner
                and (item["s"]==[1,1,1] or (item is anchor["source"][-1] and len(item["s"])==3
                     and all(type(n) in (int,float) and n!=0 for n in item["s"]))) and item["r"]==0 and item["n"]==[0,0,1]
                and len(item["p"])==3 and item["base"]==[0,0,0], "unsupported or foreign dwelling insert")
        point = [a+b-c for a,b,c in zip(point,item["p"],item["base"])]
        names.append(item["name"])
        for a in item["at"]:
            require(a["owner"]==item["h"], "foreign dwelling attribute")
            objects.append(a["h"])
        owner = item["btr"]
        objects.extend((item["h"],owner))
    x,y,u,v = scope["locator"]["window"]
    require(names==anchor["parent_names"] and point==anchor["world"] and x<=point[0]<=u and y<=point[1]<=v,
            "unlocated dwelling label")
    require(system["project_id"]==route["project_id"] and system["space"]=="ModelSpace"
            and system["parent_path"]==[], "foreign system source")
    drawing = [system[k] for k in ("owner","frame","configuration","handle")]
    drawing.append(binding["row"]["graphic"])
    for name,role in (("configuration","configuration"),("circuit","handle"),("purpose",None),("model",None),
                      ("section_mm2",None),("conductor_count",None)):
        source = fields[name]["source"]
        require(source==dict(system,handle=system[role] if role else source["handle"]), "foreign system text")
        if name in ("purpose","model"):
            drawing.append(source["handle"])
        if name in ("conductor_count","section_mm2"):
            require(source==fields["model"]["source"], "different material label")
    if system["snapshot"]==route["snapshot"]:
        require(system["owner"]==route["owner"], "mixed model owners")
        objects.extend(drawing[1:])
    for group in (objects,drawing):
        require(len(set(map(handle,group)))==len(group), "reused panel or system source identity")
    return row, dict(scope=scope, route=route, panel=panel, lamp=lamp["identity"], end=side,
                     system=system, configuration=fields["configuration"]["value"],
                     circuit=fields["circuit"]["value"], type_path=path+[attr["h"]], apartment=attr["v"])


def reviewed(subject, prior, pin, version=1):
    if pin is None:
        return {}
    kind, allowed, prefix = "panel_outgoing_v1", set(ROLES), ""
    if version == 2:
        from panel_design import ROLES as design_roles
        kind, allowed, prefix = "panel_design_v2", design_roles, "design-"
    data = authority_bytes(REVIEWS / (prefix+key_of(subject)+".json"))
    require(digest(pin) and sha256(data).hexdigest() == pin, "unapproved panel review")
    review = decode(data)
    shape(review,"kind subject prior reviewer sources")
    require(review["kind"] == kind and review["reviewer"] == "independent_panel_review"
            and key_of(review["subject"]) == key_of(subject) and review["prior"] == prior
            and type(review["sources"]) is dict and set(review["sources"]) <= allowed,
            "foreign review or obsolete combination")
    facts = {}
    if version == 2:
        source_basis = decode(authority_bytes(REVIEWS / ("basis-"+key_of(subject)+".json")))
    for role, ref in review["sources"].items():
        require(digest(ref), "invalid panel evidence address")
        data = authority_bytes(REVIEWS / (ref+".json"))
        require(sha256(data).hexdigest() == ref, "changed panel source")
        source = decode(data)
        shape(source, "subject role origin value")
        origin = source["origin"]
        shape(origin,"document locator")
        require(digest(origin["document"]) and text(origin["locator"]) and source["role"] == role
                and key_of(source["subject"]) == key_of(subject) and isinstance(source["value"],dict),
                "foreign or unlocated panel source")
        if version == 2:
            require(origin["document"] == source_basis["evidence"], "incorrect independent origin")
        facts[role] = source["value"]
    return facts


def number(s):
    require(isinstance(s,str) and re.fullmatch(r"-?(?:0|[1-9][0-9]{0,8})(?:[.][0-9]{1,12})?",s),
            "invalid panel number")
    return D(s)


def metres(measure, signed=False):
    shape(measure,"value unit")
    unit = measure["unit"]
    v = number(measure["value"])
    require(unit in ("m","mm") and (signed or v > 0), "invalid dimension or unit")
    return v if unit == "m" else v / 1000


def terminal_key(value):
    """Recognise a design port identifier, independently of its use or state."""
    require(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9一-鿿！-～:/_.+-]+", value),
            "invalid terminal identity")
    key = normalize("NFKC", value).lower()
    number = r"0*[1-9][0-9]*"
    ordinal = r"(?:[一二三四五六七八九]十?[一二三四五六七八九]?|十[一二三四五六七八九]?)"
    code = rf"(?:(?:out|qf|qs|xt|tb|wl|wp|pe|[a-z])[-_.]?)?{number}(?:[-_.:/]{number})*"
    named = rf"(?:普通照明|照明)?(?:出线口?|出线端子|端子|接线端子)(?:{number}|{ordinal})"
    require(re.fullmatch(rf"(?:[a-z]|pe|sim-[a-z]|{code}|{named})", key),
            "unassigned or malformed terminal")
    return key


def collision_key(value, selected):
    # A different port may belong to an entirely different naming scheme.
    require(isinstance(value, str) and value and value.isprintable(), "invalid peer terminal")
    key = "".join(normalize("NFKC", value).casefold().split())
    require(re.fullmatch(r"[a-z0-9一-鿿_./:+-]+", key), "invalid peer terminal")
    if key not in selected:
        try:
            terminal_key(value)
        except ValueError:
            for token in selected:
                before = "[0-9]" if token[0].isdigit() else "[a-z]" if token[0].isascii() else "(?!)"
                after = "[0-9]" if token[-1].isdigit() else "[a-z0-9]" if token[-1].isascii() else "(?!)"
                pattern = f"(?<!{before}){re.escape(token)}(?!{after})"
                require(not re.search(pattern,key) and not re.search(pattern,normalize("NFKC",value).casefold()),
                        "possible annotated terminal")
    return key


def lighting_role(record):
    # Only complete, single-purpose lighting declarations are compatible.
    shape(record,"device terminal function")
    value = record["function"]
    require(isinstance(value,str), "invalid terminal role")
    role = normalize("NFKC",value).strip().casefold()
    if role in {"spare","unused","reserved","备用","禁用","严禁接线","备用(严禁接线)"}:
        raise ValueError("reserved terminal")
    if role in {"power","动力","消防专用","非照明","应急照明"}:
        raise ValueError("incompatible terminal")
    require(role in {"lighting","照明","普通照明"}, "unresolved or mixed terminal role")


def cross_check(records, observations, row, sub, facts):
    """Don't let a lossy route projection mask conflicting installed evidence."""
    service, panel, route, system = (facts["service"], sub["panel"], sub["route"], sub["system"])
    outlet = service["outlet"]
    terminal_key(outlet)
    config = {k:v for k,v in system.items() if k != "handle"}

    def same(a,b):
        if a["snapshot"] != b["snapshot"] or handle(a["handle"]) != handle(b["handle"]):
            return False
        require(a == b, "alias in independent register")
        return True

    for f in observations:
        if not same(f["panel"],panel):
            continue
        require(f["scope"] == {k:v for k,v in sub["scope"].items() if k!="identity"}
                and f["review_status"] == "verified", "foreign panel facts")
        kind = f["kind"]
        if kind == "panel_configuration_index":
            require(f["row"] == system and f["box_tag"] == service["box_tag"]
                    and text(f["index_id"]), "different selected panel")
        elif kind == "contract_rule":
            require(f["basis"]=="applicable_contract" and f["code"] == "QD.007" and f["formula"] == "panel_face_half_perimeter_per_wire"
                    and f["scope_of_work"] == "wire", "different allowance policy")
        else:
            raise ValueError("reconcile earlier outgoing, enclosure or reserve facts first")

    for r,_ in records.get("panel_index",[]):
        if same(r["panel"],panel):
            require(r["configuration"] == config and text(r["index"]), "different configuration")
    bound = dict(panel=panel,system_row=system,outgoing_terminal=outlet)
    seen = False
    for r,_ in records.get("circuit_register",[]):
        if same(r["route"],route):
            shape(r,"panel route system_row outgoing_terminal")
            require(all(r[k]==v for k,v in bound.items()), "competing outgoing record")
            seen = True
        elif same(r["panel"],panel):
            require(collision_key(r["outgoing_terminal"], {terminal_key(outlet)}) != terminal_key(outlet), "outlet also assigned elsewhere")
    state = row["circuit"]
    require((seen and state["status"]=="verified" and state["value"]==bound) or
            (not seen and state["status"]=="unresolved" and not state.get("alternatives")
             and state["value"] is None and "evidence" not in state), "conflicting electrical register")
    ends = [[sub["panel"]],[sub["lamp"]]]
    if sub["end"]=="end":
        ends.reverse()
    ports = electrical_relations(route,ends,panel,system,{}, {},
        {k:records.get(k,[]) for k in ("termination","terminal_schedule")})["physical_terminals"]
    assigned = {}
    for r,_ in records.get("termination",[]):
        if same(r["route"],route):
            shape(r,"route device terminal end")
            side = r["end"]
            require(side in ports and ports[side]["status"]=="verified"
                    and (side!=sub["end"] or r["terminal"]==outlet), "conflicting or incomplete installation")
            assigned[key_of(r["device"]),terminal_key(r["terminal"])] = r["terminal"]
    assigned[key_of(panel),terminal_key(outlet)] = outlet
    def peer(r):
        device = key_of(r["device"])
        return device, collision_key(r["terminal"], {t for d,t in assigned if d == device})

    for r,_ in records.get("termination",[]):
        if r["route"]!=route and (same(r["device"],panel) or same(r["device"],sub["lamp"])):
            require(peer(r) not in assigned, "terminal occupied by another route")
    scheduled = set()
    for r,_ in records.get("terminal_schedule",[]):
        if same(r["device"],panel) or same(r["device"],sub["lamp"]):
            key = peer(r)
            if key in assigned:
                require(r["terminal"]==assigned[key], "ambiguous terminal spelling")
                require(key not in scheduled, "duplicate terminal declaration")
                scheduled.add(key)
                lighting_role(r)
    for r,_ in records.get("material_schedule",[]):
        if same(r["route"],route):
            k = r["field"]
            require(r["panel"]==panel and r["system_row"]==system and k in ("model","section_mm2","conductor_count")
                    and r["interval"]==[0,1] and key_of(r["value"])==key_of(row["system_fields"][k]["value"]),
                    "competing material record")


def membership(row, binding, sub, facts):
    s = facts["service"]
    shape(s,"box_tag purpose outlet wire section conductors interval other_uses splits")
    index = facts["index"]
    shape(index,"box_tag type configuration")
    tags = binding["panel"].get("tag_evidence", [])
    require(len(tags) <= 1 and all(a in binding["panel"]["attributes"] and a["text"] == s["box_tag"]
            and not (a.get("hidden") or a.get("invisible") or a.get("flags",0) & 1)
            for a in tags), "hidden or ambiguous box ID")
    require(re.fullmatch(r"(?:[0-9]*(?:[A-Za-z]{1,3}|户箱|照明配电箱)[./-]?[0-9]+(?:[-./][A-Za-z0-9]+)*|SIM)",
                         normalize("NFKC",s["box_tag"])), "unrecognised panel identifier")
    require(terminal_key(s["outlet"]) and all(assigned_id(label)
                for label in (s["box_tag"],sub["circuit"],sub["configuration"])) and index == dict(
        box_tag=s["box_tag"],type=sub["apartment"],configuration=sub["configuration"])
        and binding["panel"]["box_tag"] in (None,s["box_tag"])
        and key_of(s["interval"]) == key_of([0,1]) and s["other_uses"] == s["splits"] == [],
        "unbound or competing service")
    projected, = (i for i in binding["routes"] if i["identity"] == sub["route"])
    fields = row["system_fields"]
    native = row["native_material"]
    count = row["count"]
    require(projected["design_membership"] is None and projected["count_status"] == "native_only"
            and type(count) is int and count > 0 and row["count_basis"] == "conditional"
            and not row["visible_marks"] and row["count_evidence"] == dict(preferred=count,raw=count,observed=[],
                basis="conditional_unmarked_lighting_expression",marks=[],alternative=None)
            and all(row["system_applicability"][k]["status"] in ("verified","unresolved")
                    and row["system_applicability"][k]["design_comparison"]=="consistent"
                    for k in ("model","section_mm2","conductor_count"))
            and fields["purpose"]["value"] == s["purpose"] == "照明"
            and native["circuit"].casefold() == sub["circuit"].casefold()
            and native["wire_type"] == s["wire"] == fields["model"]["value"] == row["model"]
            and native["wire_size"] == f"{count}x{row['section_mm2']}"
            and s["section"] == row["section_mm2"] == fields["section_mm2"]["value"]
            and count == projected["self_count"] == fields["conductor_count"]["value"],
            "ambiguous service, count or material")
    wires = conductors(s["conductors"])
    require(len(wires) == count, "different service wire count")
    return wires


def conductors(values):
    require(isinstance(values,list) and all(isinstance(v,str) and v in ("L","N","PE")
            for v in values) and len(set(values)) == len(values), "duplicate or invalid wire reference")
    return set(values)


def geometry(row, sub, facts, result):
    install, face, entry, path = (facts[k] for k in ("installation","face","entry","path"))
    shape(install,"case basis bottom datum")
    shape(face,"basis width height")
    shape(entry,"side end offset approach")
    shape(path,"basis horizontal direction datum finish stations conflicts included material_effect conduit alternatives")
    require(install["basis"] == "bottom_above_finish" and install["case"] in ("ordinary","staggered")
            and assigned_id(install["datum"]) and install["datum"] == path["datum"]
            and face["basis"] == "selected_panel_face" and entry["approach"] == "straight"
            and entry["end"] == sub["end"] and path["basis"] == "reviewed_panel_route"
            and path["horizontal"] == "native_endpoints" and path["included"] == path["conflicts"] == []
            and path["material_effect"] == "invariant", "unresolved panel path or prior event")
    width,height = metres(face["width"]),metres(face["height"])
    finish,bottom,offset = metres(path["finish"],True),metres(install["bottom"]),metres(entry["offset"],True)
    top = entry["side"] == "top" and path["direction"] == "above"
    lower = entry["side"] == "bottom" and path["direction"] == "below"
    require((top and offset == height) or (lower and offset == 0), "unsupported or displaced panel entry")
    stations = path["stations"]
    require(isinstance(stations,list) and len(stations)>=2, "missing level coverage")
    for station in stations:
        shape(station,"at z")
    at = [number(t["at"]) for t in stations]
    require(at[0] == 0 and at[-1] == 1 and all(a<b for a,b in zip(at,at[1:])), "incomplete path order")
    levels = [metres(t["z"],True) for t in stations]
    rise = sum(abs(a-b) for a,b in zip(levels,levels[1:]))
    drop = (levels[-1]-finish-bottom-offset) * (1 if top else -1)
    require(drop > 0, "wrong entry direction")
    h = row["horizontal_m"]
    length = total([h,str(rise),str(drop)])
    result.update(width_m=str(width),height_m=str(height),entry_above_finish_m=str(bottom+offset),
                  rise_m=str(rise),vertical_m=str(drop),path_m=length,path_wire_m=exact(length,row["count"]))
    options = [dict(code=c["code"],size=c["size"],methods=c["methods"]) for c in row["conduits"]]
    basis = key_of([facts["service"],install,entry,stations,path["direction"],path["finish"],h])
    # The reviewer must explicitly bind each competing observation to the same wire interpretation.
    require(options and path["alternatives"]==[dict(observation=c,wire_basis=basis) for c in options],
            "unaccounted material alternative")
    if path["conduit"] is not None:
        require(options and all(c == path["conduit"] for c in options)
                and all(pipe_state((c["code"],c["size"]))=="recognized"
                        and set(c["methods"])=={"WC", "CC" if top else "FC"} for c in options), "pipe alternatives unresolved")
        result["pipe_m"] = length
    return width,height


def allowance(base, sub, facts, wires, face, observations):
    rule = facts["contract"]
    src, = (s for s in base["contract_sources"] if s["source"]["path"] == ["attachment","cells","QD.007"])
    cells = src["cells"]
    clause, = (f for f in observations if f["kind"]=="contract_rule" and f["panel"]==sub["panel"])
    require(clause["text"]==cells["E11"] and clause["cell_reference"]==src["source"]
            and clause["code_cell"]=="A11" and clause["source_cell"]=="E11", "foreign source clause")
    expected = dict(attachment=2,sheet="工程量计算规则（安装）",code="QD.007",work="wire",
                    rule="half_per_wire",version="2025",reference=key_of(src))
    require(key_of(rule)==key_of(expected) and cells["A11"]=="QD.007" and cells["B11"]=="配线"
            and cells["D11"]=="m" and re.fullmatch(
                r"(?:1、)?(?:按设计图示尺寸)?(?:以单线长度计算，)?(?:另加|加计)配电箱预留半周长(?:长度)?"
                r"(?:\r?\n2、(?:管内|桥架内|或|穿线|、|扫管|涂滑石粉|编号|焊接包头|等)+)?",
                cells["E11"])
            and base["panel_condition"]["conditional_single_wire_m"] is None, "foreign or previously used allowance")
    schedule = facts["schedule"]
    shape(schedule,"end outlet included excluded already")
    inside, outside = (conductors(schedule[k]) for k in ("included","excluded"))
    require(schedule["end"] == sub["end"] and schedule["outlet"] == facts["service"]["outlet"]
            and schedule["already"] == [] and inside and not inside & outside and inside | outside == wires,
            "unresolved, duplicate or foreign panel wire")
    return str(panel_wire_reserve(*face,len(inside),allowed=True)[1])


def combine(base, row, sub, ledger, result, datum):
    shape(ledger,"members drops recovery already")
    rows = [r for r in base["rows"] if r["classification"]=="complete"]
    existing = [r["identity"] for r in rows]
    summary = base["summary"]
    require(not summary.get("pending_controls") and ledger["already"] == []
            and ids(existing)==ids(ledger["members"]), "incomplete or obsolete member set")
    drops = summary.get("wire_combination",{}).get("members",[])
    require(sorted(map(key_of,ledger["drops"])) == sorted(map(key_of,drops))
            and ids([d["route"] for d in drops]) == ids([r["identity"] for r in rows if r["vertical_choice"] is not None]),
            "stale drop set")
    require(all(d["datum"]==datum for d in drops), "different prior vertical datum")
    ids([sub["panel"]]+[d["device"] for d in drops])
    gap = summary.get("paired_gap")
    require(ledger["recovery"] == (gap["id"] if gap else None), "different gap")
    if gap:
        ends = [e["route"] for e in gap["ends"]]
        require(len(ends)==2 and set(ids(ends))<=set(ids(existing)), "unbound recovery")
    values = [r["wire_m"] for r in rows]
    if rows:
        material, = summary["wire_materials"]
        require(all((r["model"],r["section_mm2"]) == (material["model"],material["section_mm2"])
                    == (row["model"],row["section_mm2"]) for r in rows)
                and ids(material["routes"]) == ids(existing) and material["combined_m"] is not None
                and material.get("recovery_m") == (gap["wire_m"] if gap else None),
                "different wire subtotal")
        if gap:
            values.append(gap["wire_m"])
        require(D(total(values)) == D(material["combined_m"]), "unbalanced prior ledger")
    result.update(status="complete",member_count=len(rows)+1,
                  combined_m=total(values+[result["path_wire_m"],result["allowance_m"]]))


def _evaluate(base, binding, request, records, observations, survey=None, domain=None):
    shape(request,"version route review")
    require(type(request["version"]) is int and request["version"] in (1,2), "unknown panel request")
    row,sub = subject_of(base,binding,request["route"])
    require(row["classification"]=="partial" and row["category"]=="panel_endpoint" and row["layer"]=="lighting"
            and row["full_body"] and row["in_window"] and row["in_body"] and not any(row["geometry_competition"].values())
            and row["wire_m"] is row["path_m"] is row["vertical_choice"] is row["vertical_sources"] is None
            and not row["vertical_alternatives"] and row["contract"]["panel_reserve_m"] is None,
            "unresolved geometry or existing component")
    body,window = row["region_intervals"]
    for region in (body,window):
        i, = region["intervals"]
        require(region["status"]=="partitioned" and i["native_start"] and i["native_end"] and i["segment"]==0
                and i["t"]==["0","1"] and len(i["start"])==len(i["end"])==3 and i["geometry"]=="inside" and i["start"][2]==i["end"][2]
                and D(i["length_mm"])==D(exact(row["horizontal_m"],1000))>0, "partial or nonplanar observation")
    first,last = body["intervals"][0],window["intervals"][0]
    require(first["start"]==last["start"] and first["end"]==last["end"]
            and first["start"]!=first["end"], "different endpoint witnesses")
    with localcontext() as ctx:
        ctx.prec = 80  # Same straight segment arithmetic as route_intervals.
        a,b = (tuple(Fraction(D(x)) for x in first[side][:2]) for side in ("start","end"))
        require(Segment(a,b,0).length == D(first["length_mm"]), "different planar length")
    h = row["horizontal_m"]
    require(row["horizontal_wire_m"]==exact(h,row["count"]), "different horizontal component")
    prior = key_of([base,records,observations])
    facts = reviewed(sub, prior, request["review"], request["version"])
    result = dict(status="partial",subject=sub,prior=prior,review=request["review"],
                  missing=[role for role in ROLES if role not in facts],native=row["native_material"],
                  pipe_alternatives=row["conduits"],horizontal_m=h,horizontal_wire_m=row["horizontal_wire_m"],
                  contract_pipe_basis_m=row["contract"]["pipe_basis_m"],path_m=None,pipe_m=None,
                  rise_m=None,vertical_m=None,path_wire_m=None,allowance_m=None,member_count=None,combined_m=None,
                  actual_port=None,formal_wire=None,formal_conduit=None,real_box_reserve=None,procurement=None)
    if request["version"] == 2:
        from panel_design import ROLES as design_roles, calculate
        result["missing"] = sorted(design_roles - facts.keys())
    if request["version"] == 2 and request["review"] is not None:
        cross_check(records,observations,row,sub,facts)
        wires = membership(row,binding,sub,facts)
        calculate(base,row,sub,facts,wires,observations,survey,domain,result)
    elif "index" in facts and "service" in facts:
        cross_check(records,observations,row,sub,facts)
        wires = membership(row,binding,sub,facts)
        if all(k in facts for k in ("installation","face","entry","path")):
            face = geometry(row,sub,facts,result)
            if "contract" in facts and "schedule" in facts:
                result["allowance_m"] = allowance(base,sub,facts,wires,face,observations)
                if "combination" in facts:
                    combine(base,row,sub,facts["combination"],result,facts["installation"]["datum"])
    return result


def attach(base, binding, request_path, records, observations, *, survey=None, domain=None):
    """Called with freshly recomputed data from run.run, never a serialized proposal."""
    try:
        with localcontext() as ctx:
            ctx.prec = 100
            return _evaluate(base,binding,decode(request_path.read_bytes()),records,observations,survey,domain)
    except (ArithmeticError, IndexError, KeyError, TypeError, AttributeError, OSError) as exc:
        raise ValueError("invalid or missing panel evidence") from exc
