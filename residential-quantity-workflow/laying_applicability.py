"""Source-bound design laying candidates. No change to budget admission."""
import argparse
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
import re
import unicodedata

import branch_purpose
import slab_transition
from budget import load_evidence
from contacts import endpoint_contacts
from dwelling_inventory import XDATA_FIELDS, require, wire_fields
from panel_system_row import ORIGIN_KEYS, SPEC
from route_intervals import key_of
from slab_sources import decode, handle, load, native_objects, text, vector
from workflow_io import frame_binding, write_new


LEGEND = {"CC": "在屋面或顶板内暗敷设", "FC": "在底板内暗敷设", "WC": "在墙内暗敷设"}
METHODS = re.compile(r"(?:CC|WC|FC)(?:(?: +| *[,/] *)(?:CC|WC|FC))*")
CLAUSE = re.compile(r"(统一采用|本段采用|本段不得采用|除特殊注明外统一采用|未注明时采用)(CC|WC|FC)敷设[。]?")
DEFAULTS = {"除特殊注明外统一采用", "未注明时采用"}


def fields(obj, required, error, optional=""):
    names = set(required.split())
    require(isinstance(obj, dict) and names <= obj.keys() <= names | set(optional.split()), error)


def tokens(value):
    if not text(value) or not METHODS.fullmatch(value):
        return []
    parts = re.split(r"[ ,/]+", value)
    return parts if len(parts) == len(set(parts)) else []


def observation(line):
    raw = line.get("xd", {})
    group = raw.get("linst")
    values = []
    if "linst" not in raw:
        state = "missing"
    elif not isinstance(group, list) or any(not isinstance(v, dict) or set(v) != {"v","code"}
            or type(v["code"]) is not int or v["code"] != 1000 or not isinstance(v["v"], str)
            for v in group):
        state = "malformed"
    elif not group or len(group) == 1 and not group[0]["v"].strip():
        state = "empty"
    elif len(group) > 1:
        state = "duplicate" if len({v["v"] for v in group}) == 1 else "conflicting"
    else:
        values = tokens(group[0]["v"])
        state = "observed" if values else "unsupported"
    return dict(source="entity_xdata", origin="author_or_template_unknown",
                locator="all_wire_edges/xd/linst", layer=line.get("l"), raw=group,
                status=state, methods=values, xdata=raw)


def verify_scope(document, target, name):
    require(all(document.get(k) == v for k,v in target.items()), name + " scope mismatch")


def sources(base, req, identity):
    fields(req, "version scope identity native_sha256 manifest evidence", "invalid catalog",
           "slab purpose history")
    ref = req["manifest"]
    project = load(base, ref)
    drawing = project["drawing"]
    scope = req["scope"]
    fields(scope, "drawing dwelling floor", "invalid scope")
    unit = project["dwellings"][scope["dwelling"]]
    origin = {k:drawing[k] for k in ORIGIN_KEYS}
    pins = project["sources"]
    here = (base / ref["path"]).parent
    survey = load(here, pins["survey"])
    book = load(base, req["evidence"])
    fields(book, "version scope identity native_sha256 manifest_sha256 sheets legends rows context "
                 "member rules templates", "invalid evidence extract")
    require(all(type(d["version"]) is int and d["version"] == 1 for d in (req,project,survey,book))
            and book["manifest_sha256"] == ref["sha256"] and scope["drawing"] == drawing
            and isinstance(unit["floors"],list) and all(text(f) for f in unit["floors"])
            and drawing["unit"]=="mm" and text(scope["floor"]) and scope["floor"] in unit["floors"] and text(scope["dwelling"])
            and all(text(drawing[k]) for k in ("project_id","building","revision","drawing_id"))
            and drawing["snapshot"] == pins["dwg"]["sha256"] and origin["parent_path"] == []
            and origin["space"] == "ModelSpace", "unbound source context")
    load_evidence(here, pins["dwg"], binary=True)
    for pin in project.get("survey_sources", []):
        load_evidence(here, pin, binary=True)
    frame, registry = native_objects(survey, project, identity)
    frame_binding(dict(survey,frame=frame), origin, drawing)
    matches = [v for v in survey["all_wire_edges"] if handle(v["h"]) == handle(identity["handle"])]
    require(len(matches) == 1, "missing native line")
    line = matches[0]
    for item in (survey, *registry[1].values()):
        require(all(item.get(k,scope[k])==scope[k] for k in ("dwelling","floor")), "wrong native scope")
    require(line.get("invisible",False) is False,"invisible path")
    require(type(line.get("flags",0)) is int and line.get("flags",0) in (0,128),"invalid path flags")
    target = dict(scope=scope,identity=identity,native_sha256=key_of(line))
    require(identity == dict(origin,handle=line["h"],owner=line["owner"]), "wrong line identity")
    for doc in (req,book):
        verify_scope(doc, target, "native")
    left,bottom,right,top = vector(unit["locator"]["window"],4)
    a,b,c,d = vector(survey["window"],4)
    require(a <= left < right <= c and b <= bottom < top <= d, "survey scope mismatch")
    points = [vector(p,3) for p in line["v"]]
    require(len(points) >= 2 and line["t"] in ("LINE","LWPOLYLINE") and
            (line["t"] != "LINE" or len(points)==2) and not line.get("closed")
            and not line.get("hidden") and all(x != y for x,y in zip(points,points[1:])),
            "invalid native path")
    parts = slab_transition.geometry(line)
    inside = not any(p.sweep for p in parts) and all(left <= x <= right and bottom <= y <= top for x,y,z in points)
    return project, survey, line, registry, target, book, inside


class Texts:
    """One address per declaration, many references allowed. Scope by DWG, not sheet."""
    def __init__(self, base, sheets, drawing, survey, registry):
        self.values = {}
        self.frames = {}
        db = drawing["snapshot"]
        occupied = {(db,k) for k in registry[0]}
        owners = {db:registry[2]}
        self.occupied = occupied
        self.roles = set()
        for sheet in sheets:
            fields(sheet, "drawing_id frame project_id building revision parent_path space snapshot dwg texts",
                   "invalid sheet")
            sid, snap, frame = sheet["drawing_id"], sheet["snapshot"], handle(sheet["frame"])
            require(isinstance(sheet["texts"],list) and text(sid) and sid not in self.frames and snap == sheet["dwg"]["sha256"]
                    and all(sheet[k] == drawing[k] for k in
                            ("project_id","building","revision","space","parent_path")),
                    "foreign or duplicate sheet")
            self.frames[sid] = snap,frame
            require(frame != owners.get(snap), "frame conflicts with text owner")
            self.roles.add((snap,frame))
            load_evidence(base, sheet["dwg"], binary=True)
            if sid == drawing["drawing_id"]:
                require(snap == db and frame == handle(survey["frame"]["h"]), "foreign sheet frame")
            else:
                require((snap,frame) not in occupied, "frame identity conflict")
                occupied.add((snap,frame))
            for item in sheet["texts"]:
                fields(item,"h owner t value p","invalid text identity")
                h,owner = handle(item["h"]),handle(item["owner"])
                require(h != owners.get(snap) and h != owner,"wrong text owner")
                require((snap,h) not in occupied and item["t"] in ("TEXT","MTEXT","TCH_TEXT")
                        and isinstance(item["value"],str) and item["value"].strip(),
                        "conflicting text identity")
                vector(item["p"],2)
                if snap not in owners:
                    require((snap,owner) not in occupied, "wrong text owner")
                    owners[snap] = owner
                    occupied.add((snap,owner))
                require(owner == owners[snap] and h != owner, "wrong text owner")
                self.roles.add((snap,h))
                occupied.add((snap,h))
                self.values[sid,h] = dict({k:v for k,v in sheet.items() if k not in ("texts","dwg")},
                                          **item)

    def reconcile(self, obs):
        """Check shared space declarations before using even negative purpose evidence."""
        local = {(t["snapshot"],handle(t["h"])):t for t in self.values.values()}
        primary = obs["drawing"]["snapshot"]
        labels = [i["label"] for i in obs["legend"]]
        frames = {}
        declared = set()
        for ref in obs["texts"]+labels:
            db = branch_purpose._db(ref,obs)
            sid = ref["sheet"]
            frames[sid] = db
            key = db,branch_purpose._handle(ref["h"])
            declared.add(key)
            if key in self.occupied:
                t = local.get(key)
                require(t and t["drawing_id"]==sid and t["value"]==ref["text"]
                        and ref.get("kind",t["t"])==t["t"]
                        and handle(ref.get("owner",t["owner"]))==handle(t["owner"])
                        and all(ref.get(k,t[k])==t[k] for k in
                                ("parent_path","space","drawing_id","revision","project_id","building","snapshot"))
                        and not ref.get("room_instance") and handle(ref["frame"])==handle(t["frame"]) and
                        all(abs(Decimal(str(v))-Decimal(str(w)))<=Decimal("1e-7") for v,w in
                            zip(t["p"],ref.get("xy",t["p"]),strict=True)), "different purpose text")
            reg = ref.get("registration",{})
            for snap,path in ((db,ref.get("room_instance",[])), (db,reg.get("target_path",[])),
                              (primary,reg.get("source_path",[]))):
                require(all((snap,branch_purpose._handle(v)) not in self.roles for v in path),
                        "different purpose path")
            for h in ref.get("source_frame_tags",{}):
                tag = db,branch_purpose._handle(h)
                require(tag not in self.roles, "purpose tag conflict")
                declared.add(tag)
        for sid,h in obs["sheets"].items():
            key = frames.get(sid,primary),branch_purpose._handle(h)
            declared.add(key)
            if sid in self.frames or key in self.occupied:
                require(self.frames.get(sid)==key, "different purpose frame")
        for icon in obs["legend"]:
            db = branch_purpose._db(icon["label"],obs)
            for h in [icon["insert"],*(a["h"] for a in icon["attrs"])]:
                key = db,branch_purpose._handle(h)
                require(key not in self.occupied,"different purpose symbol")
                declared.add(key)
        # Re-use across views is not a fresh declaration. Reserve even purpose-only
        # evidence against a later registration path, control point or owner.
        self.roles.update(declared)

    def registration(self, base, pin, scope):
        manifest = load(base,pin)
        spatial = manifest["sources"]["spatial"]
        here = (base/pin["path"]).parent
        sp = load(here,spatial)
        evidence = load((here/spatial["path"]).parent,sp["source_spatial"])
        trial = evidence["registration_tests"][manifest["registration_selectors"]["structure"]]
        for side,db in (("source",scope["identity"]["snapshot"]),("target",scope["structure"]["snapshot"])):
            refs = list(trial[side+"_instance_path"])
            for pair in trial["fit"]+trial["holdout"]:
                point = pair[side]
                refs.append(point["native_handle"])
                if "owner" in point:
                    refs.append(point["owner"])
            require(all((db,handle(h)) not in self.roles for h in refs),"different registration role")

    def get(self, addr):
        require(isinstance(addr,list) and len(addr)==2 and text(addr[0]), "invalid text reference")
        key = addr[0],handle(addr[1])
        require(key in self.values, "unknown text reference")
        return self.values[key]

    def legend(self, pairs):
        result = {}
        for a,b in pairs:
            sym,meaning = self.get(a),self.get(b)
            code = sym["value"]
            if code not in LEGEND:
                continue
            require(code not in result and a[0]==b[0] and meaning["value"]==LEGEND[code],
                    "conflicting legend row")
            result[code] = [sym,meaning]
        return result

    def row(self, refs):
        fields(refs, "configuration circuit purpose material", "invalid system row")
        obs = {k:self.get(v) for k,v in refs.items()}
        require(len({v["drawing_id"] for v in obs.values()})==1 and
                len({handle(v["h"]) for v in obs.values()})==4, "mixed system row")
        raw = obs["material"]["value"]
        match = SPEC.fullmatch(raw)
        if match:
            require(Decimal(match["section"])>0 and Decimal(match["size"])>0, "invalid material")
        methods = tokens(match["methods"]) if match else []
        return dict(address=refs, observations=obs, methods=methods,
                    material=raw[:match.start("methods")-1] if match else None,
                    **{k:obs[k]["value"] for k in ("configuration","circuit","purpose")})


def panel_visibility(a):
    require(a.get("hidden",False) is False and a.get("invisible",False) is False
            and type(a.get("flags",0)) is int and 0 <= a.get("flags",0) <= 15
            and not (a.get("flags",0)&1), "invisible panel")


def connection(member, target, rows, texts, devices, ends, wire, missing, conflicts):
    if member is None:
        missing.add("outgoing_membership_missing")
        return None
    fields(member, "scope identity native_sha256 source row panel ends system material circuit assignments",
           "invalid outgoing record")
    verify_scope(member,target,"outgoing")
    selected = [r for r in rows if r["address"] == member["row"]]
    require(len(selected)==1, "missing or repeated outgoing row")
    row, = selected
    label = row["configuration"]
    require(row["methods"] and row["purpose"] == member["system"]
            and row["material"] == member["material"] and row["circuit"] == member["circuit"]
            and texts.get(member["source"])["value"] == f"{label}/{row['circuit']} {row['purpose']}",
            "contradictory outgoing reference")
    if sum(r["configuration"].casefold()==label.casefold() and
           r["circuit"].casefold()==row["circuit"].casefold() for r in rows)>1:
        conflicts.add("competing_schedule")
    panels = []
    for device in devices:
        marks = [a for a in device.get("at",[]) if a["k"]=="箱号"]
        if device["h"]==member["panel"] and len(marks)!=1:
            conflicts.add("competing_panel_id")
        for a in marks:
            if a["v"].strip().casefold()==label.strip().casefold():
                require(text(a["v"]) and a["v"]==label, "uncertain panel spelling")
                panel_visibility(a)
                panels.append(device["h"])
    require(member["panel"] in panels and member["panel"] in member["ends"], "wrong outgoing panel")
    if len(panels)!=1:
        conflicts.add("panel_name_not_unique")
    require(isinstance(member["ends"],list) and len(member["ends"])==2 and len(set(member["ends"]))==2 and
            all(list(side)==[h] for side,h in zip(ends,member["ends"])), "outgoing endpoint mismatch")
    if not wire["circuit"]:
        missing.add("native_circuit_unknown")
    elif wire["circuit"] != row["circuit"]:
        conflicts.add("circuit_competition")
    parts = [wire[k] for k in ("wire_type","wire_size","conduit","diameter")]
    if not all(text(v) for v in parts):
        missing.add("native_material_unknown")
    elif f"{parts[0]}-{parts[1]}-{parts[2]}{parts[3]}" != row["material"]:
        conflicts.add("material_competition")
    require(all(d.get("invisible",False) is False and d.get("hidden",False) is False for d in devices
                if d["h"] in member["ends"]), "invisible endpoint")
    return row


def clauses(records, texts, target, row, limit):
    rules = {}
    for r in records:
        fields(r,"source quote scope identity native_sha256 system material circuit span via overrides",
               "invalid clause fields")
        verify_scope(r,target,"clause")
        if row:
            require((r["system"],r["material"],r["circuit"]) ==
                    (row["purpose"],row["material"],row["circuit"]), "clause scope mismatch")
        addr = r["source"]
        obs = texts.get(addr)
        key = obs["drawing_id"],handle(obs["h"])
        require(key not in rules and obs["value"] == r["quote"], "duplicate clause or wrong quote")
        require(isinstance(r["span"],list) and len(r["span"])==2, "invalid interval")
        start,stop = r["span"]
        require(text(start) and text(stop), "invalid interval")
        a,b = Fraction(start),Fraction(stop)
        require(0 <= a < b <= limit, "invalid interval")
        match = CLAUSE.fullmatch(r["quote"])
        rules[key] = dict(r, start=a,stop=b,action=match[1] if match else None,
                          code=match[2] if match else None)
    for r in rules.values():
        for link in ("via","overrides"):
            if r[link] is None:
                continue
            obs = texts.get(r[link])
            ref = rules.get((obs["drawing_id"],handle(obs["h"])))
            require(ref and ref is not r and ref["code"] and ref["via"] is None
                    and (ref["system"],ref["material"],ref["circuit"]) ==
                    (r["system"],r["material"],r["circuit"]), "invalid rule reference")
            if link=="via":
                require(r["quote"] in ("同上","其余同") and ref["action"]=="统一采用",
                        "invalid propagation reference")
                r.update(action=ref["action"],code=ref["code"])
            else:
                require(r["action"]=="本段采用" and ref["action"] in DEFAULTS
                        and ref["start"] <= r["start"] < r["stop"] <= ref["stop"],
                        "invalid local override")
                r["overrides"]=ref["source"]
    return [rules[k] for k in sorted(rules)]


def partition(rules, limit, native, row, missing, conflicts):
    cuts = sorted({Fraction(0),Fraction(limit)} | {v[k] for v in rules for k in ("start","stop")})
    result = []
    for a,b in zip(cuts,cuts[1:]):
        scoped = [r for r in rules if r["start"]<=a<b<=r["stop"]]
        excluded = [r["overrides"] for r in scoped if r["overrides"]]
        active = [r for r in scoped if r["source"] not in excluded]
        negative = [r for r in active if r["action"]=="本段不得采用"]
        positive = [r for r in active if r["code"] and r not in negative]
        methods = sorted({r["code"] for r in positive})
        denied = sorted({r["code"] for r in negative})
        if any(not r["code"] for r in active):
            missing.add("unresolved_clause_or_reference")
        if len(methods)>1 or set(methods)&set(denied):
            conflicts.add("competing_rules")
        if row and (set(methods)-set(row["methods"]) or
                    native and (set(methods)-set(native) or set(native)-set(row["methods"]))):
            conflicts.add("method_competition")
        result.append(dict(span=[str(a),str(b)], methods=methods, prohibited=denied,
                           sources=[x["source"] for x in active], overridden=excluded))
    return result


def history_row(row, methods, capture):
    material = row["observations"]["material"]
    if row["methods"] != [item["value"] for item in methods]:
        return False
    origin = {k:material[k] for k in ("project_id","drawing_id","revision","building","snapshot",
                                       "space","parent_path","owner","frame")}
    origin.update(configuration=row["observations"]["configuration"]["h"],handle=material["h"])
    match = SPEC.fullmatch(material["value"])
    if not match:
        return False
    spans = [list(m.span()) for m in re.compile("[A-Za-z]+").finditer(material["value"],*match.span("methods"))]
    if spans!=[t["span"] for t in methods]:
        return False
    for item in methods:
        a,b = item["span"]
        if (item["source"] != origin or item["raw"] != material["value"] or
                item["native_path"]!=["objects",material["h"],"text"] or item["capture_sha256"]!=capture or
                item["scope"]!="system_row_design" or item["unit"] is not None or
                item["row"] != dict(origin,handle=row["observations"]["circuit"]["h"]) or
                any(abs(a-b)>1e-7 for a,b in zip(vector(item["wcs"],3)[:2],material["p"])) or item["token"]!=item["value"] or
                item["token"]!=material["value"][a:b]):
            return False
    return True


def supplementary(base, req, target, line, row_fields, missing, conflicts, texts, row):
    scope = target["scope"]
    ident = target["identity"]
    pin = req["manifest"]["sha256"]
    result = {}
    if "purpose" in req:
        p = req["purpose"]
        report = branch_purpose.query(base/p["path"],p["sha256"],ident)
        require(report["sources"]["manifest"]["sha256"]==pin, "foreign purpose")
        result["purpose"] = {k:report[k] for k in ("status","alternatives","missing")}
        obs = load((base/p["path"]).parent,load(base,p)["observations"])
        texts.reconcile(obs)
        if row:
            for projected in obs["symbols"].values():
                for a in projected["attrs"]:
                    if a["k"]=="箱号" and a["v"]==row["configuration"]:
                        panel_visibility(a)
        if row and report["status"]=="INSUFFICIENT_EVIDENCE":
            missing.add("purpose_unconfirmed")
        if report["status"]=="AMBIGUOUS":
            conflicts.add("purpose_unresolved")
        if row and "local_bonding" in report["alternatives"]:
            conflicts.add("bonding_vs_outgoing")
    if "slab" in req:
        p = req["slab"]
        report = slab_transition.query(base/p["path"],p["sha256"],ident)
        require(report["sources"]["manifest"]==pin and report["sources"]["native"]==key_of(line)
                and all(report["scope"][k]==scope[k] for k in ("floor","dwelling")), "foreign slab")
        texts.registration(base,req["manifest"],report["scope"])
        result["slab"] = {k:report[k] for k in ("status","scope","mode","issues","events","ledger_complete")}
    if "history" in req:
        view = load(base,req["history"])
        require(view["inputs"]["manifest"]==pin and view["scope"]["building"]==scope["drawing"]["building"]
                and all(view["scope"][k]==scope[k] for k in ("floor","dwelling")), "foreign view")
        selected = [r for r in view["rows"] if r["identity"]==ident]
        require(len(selected)==1 and selected[0]["native_material"]==wire_fields(line), "foreign history row")
        old = selected[0]
        methods = old["system_fields"].get("methods",[])
        if methods:
            require(any(history_row(r,methods,old["capture_sha256"]) for r in row_fields), "different system source")
        result["history"] = {k:old[k] for k in ("classification","full_body","reasons","geometry_competition",
                                                   "system_applicability","region_classes")}
        if old["full_body"] is not True:
            missing.add("outside_body")
        if old["geometry_competition"]["gaps"] or old["geometry_competition"]["overlaps"]:
            missing.add("independent_geometry_hold")
    return result


def coincidences(survey, line):
    # A shared vertex is a search hint only. Do not join adjacent lines.
    hits = []
    for other in survey["all_wire_edges"]:
        if other is line or not other.get("v") or other["owner"]!=line["owner"]:
            continue
        for i in (0,-1):
            for j in (0,-1):
                if line["v"][i]==other["v"][j]:
                    hits.append(dict(side=i,handle=other["h"],other_side=j,
                                     owner=other["owner"],native_sha256=key_of(other)))
    return sorted(hits,key=lambda h:(h["side"],h["handle"],h["other_side"]))


def comparison(wire,codes,rows,context):
    """Compare fields without upgrading same-name observations to membership."""
    circuit = wire["circuit"]
    near = []
    for row in rows:
        if text(circuit) and row["circuit"].casefold()==circuit.casefold():
            near.append(dict(address=row["address"],exact=circuit==row["circuit"],
                             unrepresented=sorted(set(codes)-set(row["methods"])),
                             combined=len(row["methods"])>1,
                             material_match=row["material"]==(
                                 "{wire_type}-{wire_size}-{conduit}{diameter}".format(**wire))))
    mentions = [t for group in context for t in group["observations"]
                if text(circuit) and t["value"].casefold()==circuit.casefold()]
    return dict(same_label_rows=near,other_label_mentions=mentions,authority=None)


# These cues can withhold a candidate, never assign a method or a scope.
DIRECTIVE = re.compile(
    r"[不勿莫]|(?<!门)禁|禁[止用穿入埋走设]|避让|避免|无需|无须|取消|废止|作废|停用|无效|拒绝|"
    r"限[制于用走设埋经穿定采]|仅|只[许能准可走]|唯有|须|应[当按由走经设改在从穿埋用此以]|排除|避开|绕行|"
    r"采用|敷|暗埋|预埋|明配|暗配|改|替|换[为成用]|更换|变更|转为|转入|调整|"
    r"除(?!湿机)|例外|特殊|未注|未标|另|详(?!图$)|(?<!意)见|参照|依照|按(?!钮)|同上|同下|余同|"
    r"本段|此段|该段|本线|该线|本回路|该回路|顶板|底板|楼板|吊顶|板内|屋面|[墙梁板顶地][内中]|穿墙|"
    r"沿|布管|布线|[走经入穿转贴][线管墙顶地板梁]|埋管|管路|线槽|走向|转走|上翻|下翻"
)
ENGLISH_DIRECTIVE = re.compile(
    r"(?<![a-z])(?:no(?!\s*\.\s*\d)|not|never|without|avoid|omit|except[a-z]*|unless|only|instead|"
    r"shall|must|forbid[a-z]*|prohibit[a-z]*|banned|ban|exclud[a-z]*|restrict[a-z]*|"
    r"replac[a-z]*|rerout[a-z]*|substitut[a-z]*|alternat[a-z]*|see|refer[a-z]*|per\s+detail)(?![a-z])"
)
METHOD_MENTION = re.compile(r"(?<![a-z])[cfw][^a-z0-9]*c(?![a-z])")


def compact_text(value):
    return "".join(c for c in unicodedata.normalize("NFKC", value).casefold() if c.isalnum())


def possible_instruction(value, subject, label):
    """Screen unassigned text. Never normalize evidence used by clauses()."""
    folded = unicodedata.normalize("NFKC", value).casefold()
    compact = compact_text(folded)
    # A qualified mention of the bound outgoing label cannot be cleared by
    # failing to recognize its verb. An exact repeated label is just a reference.
    return bool((subject and subject in compact and compact not in (subject, label))
                or DIRECTIVE.search(compact) or ENGLISH_DIRECTIVE.search(folded)
                or METHOD_MENTION.search(folded))


def unmapped_instruction(texts, book, rows, rules):
    """Only identified, exact structural fields can account for a method mention."""
    covered = {(r["source"][0], handle(r["source"][1])) for r in rules}
    for pair in book["legends"]:
        a, b = pair
        symbol, meaning = texts.get(a)["value"], texts.get(b)["value"]
        if a[0] == b[0] and (LEGEND.get(symbol) == meaning or
                            (symbol, meaning) == ("CT", "在桥架内敷设")):
            covered.update((sheet, handle(h)) for sheet, h in pair)
    for sheet, h in book["templates"]:
        if tokens(texts.get([sheet, h])["value"]):
            covered.add((sheet, handle(h)))
    # A parsed specification already accounts for its exact methods suffix.
    materials = {}
    for row in rows:
        if row["methods"]:
            sheet, h = row["address"]["material"]
            materials[sheet, handle(h)] = row["material"]
    member = book["member"]
    label = texts.get(member["source"])["value"] if member else ""
    subject = compact_text(label.removesuffix(" " + member["system"])) if member else ""
    label = compact_text(label)
    return any(possible_instruction(materials.get(key, item["value"]), subject, label)
               for key, item in texts.values.items() if key not in covered)


def evaluate(base, req, identity):
    project,survey,line,registry,target,book,inside = sources(base,req,identity)
    texts = Texts((base/req["evidence"]["path"]).parent,book["sheets"],project["drawing"],survey,registry)
    legend = texts.legend(book["legends"])
    rows = sorted((texts.row(r) for r in book["rows"]), key=lambda x:x["address"]["circuit"])
    context = []
    for k in ("context","sheets","legends","rules","templates","rows"):
        require(isinstance(book[k],list),"invalid evidence collection")
    for group in book["context"]:
        fields(group,"topic refs","invalid context group")
        require(text(group["topic"]) and isinstance(group["refs"],list) and group["refs"],"empty context")
        context.append(dict(topic=group["topic"], observations=[texts.get(ref) for ref in group["refs"]],
                            applicability="context_only"))
    native = observation(line)
    codes = native["methods"]
    missing,conflicts = set(),set()
    if not inside:
        missing.add("curved_path_unverified" if any(line.get("bulges",[])) else "outside_window")
    if native["status"]=="conflicting":
        conflicts.add("conflicting_native_methods")
    if not codes:
        missing.add("native_"+native["status"])
    if set(codes)-legend.keys():
        missing.add("missing_legend")
    templates = [texts.get(ref) for ref in book["templates"]]
    if codes and any(v["value"]!=native["raw"][0]["v"] for v in templates):
        conflicts.add("template_competition")
    devices = survey.get("device_instances",[])
    contacts = endpoint_contacts([line], devices, survey.get("geometry_definitions",{}))
    ends = [p["devices"] for p in contacts["edges"][identity["handle"]]]
    if any(len(end)!=1 or not any(group for hits in end.values()
            for k,group in hits.items() if k!="point_members") for end in ends):
        missing.add("independent_endpoint_or_continuity")
    wire = wire_fields(line)
    for k,group in XDATA_FIELDS.items():
        if group=="linst":
            continue
        records = line.get("xd",{}).get(group,[])
        if (not isinstance(records,list) or len(records)!=1 or set(records[0])!={"code","v"}
                or type(records[0]["code"]) is not int or records[0]["code"]!=1000 or not text(wire[k])):
            missing.add("unreliable_"+k)
    member = book["member"]
    row = connection(member,target,rows,texts,devices,ends,wire,missing,conflicts)
    if not rows:
        missing.add("system_row_missing")
    extra = supplementary(base,req,target,line,rows,missing,conflicts,texts,row)
    limit = len(line["v"])-1
    rules = clauses(book["rules"],texts,target,row,limit)
    if member is not None:
        assignments = [{k:r[k] for k in ("source","span","quote","via","overrides")} for r in book["rules"]]
        require(isinstance(member["assignments"],list) and
                sorted(map(key_of,member["assignments"]))==sorted(map(key_of,assignments)),
                "different scope assignment")
    segments = partition(rules,limit,codes,row,missing,conflicts)
    used = {k for part in segments for k in part["methods"]}
    if not rules:
        missing.add("no_scoped_laying_rule")
    if unmapped_instruction(texts, book, rows, rules):
        missing.add("unmapped_laying_text")
    if conflicts:
        status = "AMBIGUOUS"
    elif missing:
        status = "INSUFFICIENT_EVIDENCE"
    elif all(set(codes)<=set(part["prohibited"]) for part in segments):
        status = "NOT_APPLICABLE"
    elif all(part["methods"] for part in segments) and used==set(codes):
        status = "SUPPORTED_CANDIDATE"
    elif used and any(not p["methods"] for p in segments):
        status = "PARTIAL_CANDIDATE"
    else:
        status = "INSUFFICIENT_EVIDENCE"
    if status!="NOT_APPLICABLE" and any(not x["methods"] for x in segments):
        missing.add("unassigned_intervals")
    if used!=set(codes) and len(codes)>1:
        missing.add("transition_unlocated")
    slab = extra.get("slab",{})
    next_checks = set(missing)|set(conflicts)
    if not slab:
        next_checks.add("slab_registration_missing")
    else:
        next_checks.update(slab["issues"])
    eligible = (status=="SUPPORTED_CANDIDATE" and codes==["CC"] and
                slab.get("mode")=="along_slab" and slab.get("status") in ("candidate","verified") and
                not set(slab["issues"])-{"ledger_incomplete"})
    return dict(version=1,kind="design_laying_observation",status=status,**target,native=native,
                native_path={k:line[k] for k in ("t","v","bulges") if k in line}, templates=templates,
                legend=legend,system_rows=rows,context=context,endpoint_witnesses=ends,
                comparison=comparison(wire,codes,rows,context),
                endpoint_coincidences=coincidences(survey,line),
                contact_limits=contacts["limitations"],member=member,wire_fields=wire,
                circuit_state="schedule_match" if row and not conflicts and not missing else "unconfirmed",
                clauses=[dict(r,observation=texts.get(r["source"])) for r in book["rules"]],
                intervals=segments if status in ("SUPPORTED_CANDIDATE","PARTIAL_CANDIDATE","NOT_APPLICABLE") else [],
                possible_intervals=segments,missing=sorted(missing),
                conflicts=sorted(conflicts),along_slab_candidate=eligible,checks=sorted(next_checks),
                sources={k:req[k] for k in ("manifest","evidence","history","purpose","slab") if k in req},
                grants=dict.fromkeys(("construction","connection","circuit","control","material","budget",
                        "execution","formal_wire","formal_conduit","real_box_reserve","procurement",
                        "whole_dwelling_coverage")),**extra)


def query(path, pin, identity):
    path = Path(path).resolve()
    req = load(path.parent, dict(path=path.name,sha256=pin))
    try:
        return dict(evaluate(path.parent,req,identity),catalog_sha256=pin)
    except (KeyError, TypeError, AttributeError, IndexError, ArithmeticError) as exc:
        raise ValueError("invalid laying evidence") from exc


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("catalog","sha256","identity","output"):
        parser.add_argument("--"+option,required=True)
    args = parser.parse_args()
    write_new(Path(args.output), query(args.catalog,args.sha256,decode(Path(args.identity).read_bytes())))
