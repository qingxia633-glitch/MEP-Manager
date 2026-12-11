"""Read-only, object-scoped residential panel and outgoing-row evidence."""
import math
import re
from decimal import Decimal

from budget import load_evidence, panel_wire_reserve
from local_vertical import require


# Grammar for the supported graphical-row notation. Product semantics come from the project.
SPEC = re.compile(r"(?P<model>[\w./]+)-(?P<count>[1-9]\d*)\s*[xX×]\s*"
                  r"(?P<section>\d+(?:\.\d+)?)-(?P<pipe>[A-Za-z]+)(?P<size>\d+(?:\.\d+)?)"
                  r"-(?P<methods>[A-Za-z]+(?:[\s,/]+[A-Za-z]+)*)")
SIZE = re.compile(r"([1-9]\d*)\s*[xX×]\s*(\d+(?:\.\d+)?)")
ORIGIN_KEYS = ("project_id", "drawing_id", "snapshot", "space", "parent_path")


class ProjectSources:
    """Resolve addresses only within the selected profile's evidence index."""
    def __init__(self, base, pins):
        self.base = base
        self.pins = {(p["path"], p["sha256"]) for p in pins}
        self.cache = {}

    def read(self, pin, binary=False):
        key = (pin["path"], pin["sha256"])
        require(key in self.pins, "source outside project evidence index")
        if (key, binary) not in self.cache:
            self.cache[key, binary] = load_evidence(self.base, pin, binary=binary)
        return self.cache[key, binary]

    def at(self, ref):
        require(isinstance(ref["path"],list), "invalid evidence pointer")
        obj = self.read(ref["source"])
        for key in ref["path"]:
            if isinstance(obj, list):
                require(type(key) is int and 0 <= key < len(obj), "invalid evidence list index")
            else:
                require(isinstance(obj, dict) and isinstance(key, str) and key in obj,
                        "invalid evidence field address")
            obj = obj[key]
        return obj

    def capture(self, pin, snapshot):
        cap = self.read(pin)
        require(cap["origin"]["sha256"] == snapshot, "foreign native capture snapshot")
        self.read(cap["origin"], binary=True)
        return cap


def native(cap, h, kind, path, space):
    obj = cap["objects"][h]
    require(obj["h"] == h and obj["type"] == kind and obj.get("parent_path", []) == path
            and obj.get("space", "ModelSpace") == space, "foreign native object or instance path")
    return obj


def point_in(point, rect):
    require(len(rect) == 4 and all(math.isfinite(v) for v in rect) and
            rect[0] < rect[2] and rect[1] < rect[3], "invalid reviewed window")
    return rect[0] <= point[0] <= rect[2] and rect[1] <= point[1] <= rect[3]


def row_projection(cap, pin, layout, view, drawing, system, registry):
    frame = cap["frames"][view["title_id"]]
    require(view["issue"] == drawing["revision"] and view["building"] == drawing["building"] and
            view["sheet"] == layout["system_drawing"] and view["frame_instance"], "system frame mismatch")
    tags = {"drawing_id":view["sheet"], "revision":view["issue"], "building":view["building"], "unit":"mm"}
    for field, value in tags.items():
        observed = [a["text"] for a in frame["attributes"] if a["owner"] == frame["h"] and
                    a["tag"] == drawing["frame_tags"][field]]
        require(observed == [value], "system title frame attribute mismatch")
    path, space = layout["system_parent_path"], layout["system_space"]
    require(frame["h"] == view["title_id"] and frame.get("parent_path", []) == path and
            frame.get("space", "ModelSpace") == space, "system frame instance mismatch")
    address = system["source"]
    row_key = {"project_id":drawing["project_id"], "drawing_id":view["sheet"], "revision":view["issue"],
               "building":view["building"], "snapshot":cap["origin"]["sha256"], "space":space,
               "parent_path":path, "owner":frame["owner"], "frame":frame["h"],
               "configuration":address["panel_title"], "handle":address["circuit"]}
    require(registry["row"] == row_key and registry["roles"] == {role:address[role] for role in
            ("panel_title","circuit","material","purpose")} and
            registry["graphic"] == layout["row_graphic"] and registry["window"] == layout["row_window"], "reviewed row binding mismatch")
    records = {}
    window = layout["row_window"]
    require(point_in(window[:2], view["bounds"]) and point_in(window[2:], view["bounds"]),
            "row window outside system frame")
    for role in ("panel_title","circuit","purpose","material"):
        obj = native(cap, address[role], "TEXT", path, space)
        point = obj["wcs"] if path else obj["insert"]
        require(obj["owner"] == frame["owner"] and not obj.get("invisible") and
                isinstance(obj["text"],str) and obj["text"].strip() and
                point_in(point, view["bounds"] if role == "panel_title" else window), "TEXT outside reviewed row window")
        records[role] = obj
    require(len({r["h"] for r in records.values()}) == 4, "reused row role")
    graphic = native(cap, layout["row_graphic"], "LWPOLYLINE", path, space)
    vertices = graphic["wcs_vertices"] if path else graphic["xyseb"]
    require(graphic["owner"] == frame["owner"] and len(vertices) >= 2 and
            all(point_in(v, window) for v in vertices) and
            [str(v).casefold() for code,v in graphic["xdata"]["linenum"] if code == 1000]
            == [records["circuit"]["text"].casefold()], "wrong row graphic")
    def token(role, span, value, unit=None):
        r = records[role]
        return {"value":value, "unit":unit, "raw":r["text"], "span":list(span),
                "token":r["text"][slice(*span)], "wcs":r["wcs"] if path else r["insert"],
                "source":dict(row_key,handle=r["h"]), "capture_sha256":pin["sha256"],
                "native_path":["objects",r["h"],"text"], "row":row_key, "scope":"system_row_design"}
    fields = {}
    for field,role in (("configuration","panel_title"),("circuit","circuit"),("purpose","purpose")):
        val = records[role]["text"]
        fields[field] = token(role,(0,len(val)),val)
    material = records["material"]["text"]
    require(address.get("raw",material) == material and
            system.get("circuit",records["circuit"]["text"]).casefold() == records["circuit"]["text"].casefold(),
            "system profile differs from native row")
    result = {"identity":row_key, "fields":fields, "view":view, "row_window":window,
              "graphic":graphic["h"], "registry_binding":layout["row_registry"], "table_cell":None, "cable_cores":None, "circuit_count":None,
              "material_text":token("material",(0,len(material)),material)}
    match = SPEC.fullmatch(material)
    if not match:
        return dict(result, material_status="unsupported_notation")
    for field,group,unit in (("model","model",None),("conductor_count","count","conductors"),
                             ("section_mm2","section","mm2"),("conduit_code","pipe",None),
                             ("conduit_size","size","design_designation")):
        value = match[group]
        if field == "conductor_count":
            value = int(value) if (system.get("product_basis") == "individual_conductor" and
                                   system.get("wire_type") == match["model"]) else None
        if group in ("section","size"):
            require(Decimal(value) > 0, "nonpositive material designation")
        fields[field] = token("material", match.span(group), value, unit)
    fields["methods"] = [token("material",m.span(),m.group())
                         for m in re.compile("[A-Za-z]+").finditer(material,*match.span("methods"))]
    return dict(result, material_status="parsed")


def visible_marks(line, capture, identity):
    found = {}
    for m in line["marks"]:
        marker = native(capture,m["marker"],"INSERT",identity["parent_path"],identity["space"])
        raw = marker.get("xdata",{}).get("KeyOwnWireId",[])
        require(marker["owner"] == identity["owner"] and not marker.get("invisible") and
                [v for c,v in raw if c == 1001] == ["KeyOwnWireId"] and raw[0] == [1001,"KeyOwnWireId"] and
                [v for c,v in raw if c == 1000] == ["KeyOwnWireId"] and
                [v for c,v in raw if c == 1005] == [line["handle"]] and m["target"] == line["handle"],
                "wrong native marker backlink")
        attrs = [a for a in marker["attributes"] if a.get("tag") == "N"]
        require(len(attrs) == 1 and attrs[0]["owner"] == marker["h"] and attrs[0]["h"] == m["attrib"]
                and attrs[0].get("type") == "ATTRIB" and not attrs[0].get("flags",0) & 1 and
                not attrs[0].get("invisible") and re.fullmatch(r"[1-9]\d*", attrs[0]["text"]) and
                int(attrs[0]["text"]) == m["value"], "invalid visible count instance")
        found[marker["h"]] = {"marker":marker["h"],"attrib":attrs[0]["h"],"raw":attrs[0]["text"],
                              "backlink":raw,"value":m["value"],"target":identity,"interval":[0,1]}
    return list(found.values())


def route_projection(line, cap, row, facts, configuration_bound, preference, capture_pin):
    ident = dict(line["identity"],owner=line["owner"])
    raw = native(cap,line["handle"],"LWPOLYLINE",ident["parent_path"],ident["space"])
    require(raw["owner"] == ident["owner"], "route owner mismatch")
    size = [v for c,v in raw.get("xdata",{}).get("lnoar",[]) if c == 1000]
    original = line["normalized"]["wire_size"]
    require(size == ([original] if original else []) or size == [""] and not original,
            "native self field differs from inventory")
    parsed = SIZE.fullmatch(original or "")
    wire_model = row["fields"].get("model",{}).get("value")
    individual = (row["fields"].get("conductor_count",{}).get("value") is not None and
                  line["normalized"]["wire_type"] == wire_model)
    own = int(parsed[1]) if parsed and individual else None
    marks = visible_marks(line,cap,ident)
    invalid_mark = line.get("count_status") == "invalid_binding"
    counts = {m["value"] for m in marks}
    conflict = len(counts | ({own} if own is not None else set())) > 1
    single = next(iter(counts)) if len(counts) == 1 else None
    indices = [f for f in facts if f["kind"] == "outgoing_member" and f.get("route") == ident and f.get("index_id")]
    local = line["normalized"]
    observed = {"model":local["wire_type"],"section_mm2":parsed[2] if parsed else None,
                "conductor_count":single if counts else own,"conduit_code":local["conduit"],
                "conduit_size":local["diameter"],"methods":local["laying"]}
    comparison = {}
    for k, v in observed.items():
        f = row["fields"].get(k)
        alternatives = [t["value"] for t in f] if isinstance(f,list) else [f["value"]] if f else []
        comparison[k] = ("unresolved" if v in (None,"") or not alternatives or None in alternatives else
                         "consistent" if v in alternatives else "competing")
    applicable = {}
    member = None
    if configuration_bound and len(indices) == 1 and indices[0].get("row") == row["identity"]:
        member = indices[0]["index_id"]
        for key in indices[0]["fields"]:
            require(key in {"model","section_mm2","conductor_count","conduit_code","conduit_size","methods"}
                    and key in row["fields"], "undefined applicability field")
            if key in {"conductor_count","section_mm2"} and comparison["model"] == "competing":
                continue
            if key == "conduit_size" and comparison["conduit_code"] == "competing":
                continue
            if key == "conductor_count" and (invalid_mark or counts or own is not None):
                continue
            if comparison[key] != "competing" and (key == "methods" or row["fields"][key]["value"] is not None):
                applicable[key] = row["fields"][key]
    return {"identity":ident,"native_fields":line["normalized"],"native_xdata":raw.get("xdata",{}),
            "capture_sha256":capture_pin["sha256"],"field_comparison":comparison,
            "visible_marks":marks,"self_count":own,"count_status":"invalid_binding" if invalid_mark else "conflicting" if conflict else
            ("direct" if marks else "native_only" if own is not None else "unresolved"),
            "preferred_count":single if not invalid_mark and (not conflict or preference) else None,
            "preference_source":preference if conflict and single is not None else None,
            "row_reference":row["identity"],"system_fields":applicable,"design_membership":member,
            "actual_circuit":None,"physical_port":None,"material_quantity":None}


def reserve_basis(facts, routes, library):
    dims = [f for f in facts if f["kind"] == "panel_face_dimensions"]
    entries = [f for f in facts if f["kind"] == "entering_conductors"]
    clauses = [f for f in facts if f["kind"] == "contract_rule"]
    result = {"conditional_single_wire_m":None, "formal_single_wire_m":None, "procurement":None,
              "formal_admission":"not_executed",
              "formula":"N*(W+H)", "unresolved":[]}
    for name,records in (("face_dimensions",dims),("entering_conductors",entries),("contract_rule",clauses)):
        if len(records) != 1:
            result["unresolved"].append(name)
    if len(clauses) == 1:
        rule = clauses[0]
        codes = [r.get("合同依据") for r in library["rules"] if r["id"] == "RES-E-022"]
        if (codes != [rule["code"]] or rule.get("scope_of_work") != "wire" or
            rule.get("formula") != "panel_face_half_perimeter_per_wire" or not rule.get("text") or
            not rule.get("source_cell")):
            result["unresolved"].append("inapplicable_contract_rule")
    if result["unresolved"]:
        return result
    face = dims[0]
    require(face["unit"] in {"m","mm"}, "unknown panel dimension unit")
    factor = Decimal("0.001") if face["unit"] == "mm" else Decimal(1)
    dimensions = []
    for axis in ("width","height"):
        require(isinstance(face[axis],str) and re.fullmatch(r"\d+(?:\.\d+)?",face[axis]), "invalid face dimension")
        value = Decimal(face[axis])*factor
        require(value > 0, "nonpositive face dimension")
        dimensions.append(value)
    wires = set()
    for entry in entries[0]["entries"]:
        require(any(r["identity"] == entry["route"] for r in routes) and entry["end"] in {"start","end"},
                "foreign panel-entry route or endpoint")
        require(isinstance(entry["conductors"],list) and entry["conductors"], "missing conductor identities")
        for wire in entry["conductors"]:
            require(isinstance(wire,str) and wire.strip() and wire not in wires,"duplicate or empty entering conductor")
            wires.add(wire)
    if not wires:
        result["unresolved"].append("entering_conductors")
    else:
        _, trial = panel_wire_reserve(*dimensions,len(wires),allowed=True)
        result.update(conditional_single_wire_m=str(trial),width_m=str(dimensions[0]),height_m=str(dimensions[1]),entering_count=len(wires),
                      conditional_expression={"operation":"count_times_panel_half_perimeter",
                                              "width_m":str(dimensions[0]),"height_m":str(dimensions[1]),
                                              "conductors":sorted(wires),"unit":"single_wire_m"},
                      status="evidence_complete_pending_quantity_admission")
    return result


def analyze(base, selection, pins, drawing, scope, inventory, system, library):
    sources = ProjectSources(base, pins)
    layout = sources.read(selection)
    require(layout["version"] == 1 and layout["scope"] == dict(drawing,**scope), "panel field scope mismatch")
    plan = sources.capture(layout["plan_capture"],drawing["snapshot"])
    cap = sources.capture(layout["system_capture"],layout["system_snapshot"])
    panel_id = layout["panel"]
    panels = [d for d in inventory["devices"] if d["kind"] == "panel" and
              dict(d["identity"],owner=d["evidence"]["owner"]) == panel_id]
    require(len(panels) == 1 and all(panel_id[k] == drawing[k] for k in ORIGIN_KEYS),
            "selected panel is not a unique surveyed instance")
    device = panels[0]
    insert = native(plan,panel_id["handle"],"INSERT",panel_id["parent_path"],panel_id["space"])
    require(insert["owner"] == panel_id["owner"] and insert["name"] == device["block"] and
            insert["definition"] == device["evidence"]["definition"], "wrong panel block instance")
    view = sources.at(layout["view"])
    border = sources.at(layout["visible_border"])
    require(border["input_instance"] == view["frame_instance"] and border["bounds"] == view["bounds"] and
            border["paths"] and all(path and path[0] == view["frame_instance"] for path in border["paths"]),
            "visible frame instance or extent mismatch")
    registry = sources.at(layout["row_registry"])
    require(registry["panel"] == panel_id and registry["instance_scope"] == scope,
            "configured row selection belongs to another panel or dwelling")
    row = row_projection(cap, layout["system_capture"],layout,view,drawing,system,registry)
    chain = [{"source":ref,"value":sources.at(ref)} for ref in layout["selection_evidence"]]
    # These are scoped source records, independently of the row locator and native text.
    kinds = {"panel_configuration_index":"design_index", "outgoing_member":"outgoing_schedule",
             "entering_conductors":"verified_entry_schedule", "panel_face_dimensions":"selected_panel_face",
             "contract_rule":"applicable_contract"}
    facts = []
    unresolved_facts = []
    register = layout["observation_register"]
    observations = sources.at(register)
    require(isinstance(observations,list), "expected complete scoped observation register")
    for i,f in enumerate(observations):
        ref = dict(register,path=[*register["path"],i])
        if f.get("panel") == panel_id and f.get("scope") == scope:
            if (f.get("review_status") != "verified" or f.get("kind") not in kinds or
                    f.get("basis") != kinds[f["kind"]]):
                unresolved_facts.append(ref)
                continue
            if f["kind"] == "contract_rule":
                cells = sources.at(f["cell_reference"])
                code_cell = re.fullmatch(r"([A-Z]+)([1-9]\d*)", f["code_cell"])
                text_cell = re.fullmatch(r"([A-Z]+)([1-9]\d*)", f["source_cell"])
                require(code_cell and text_cell and code_cell[1] != text_cell[1] and code_cell[2] == text_cell[2],
                        "contract code and text must occupy separate cells on one row")
                require(cells.get(f["code_cell"]) == f["code"] and cells.get(f["source_cell"]) == f["text"],
                        "contract rule differs from source cells")
            facts.append(dict(f,source_reference=ref))
    indices = [f for f in facts if f["kind"] == "panel_configuration_index" and f.get("index_id")
               and f.get("box_tag")]
    tag_name = layout.get("panel_tag_attribute")
    tag_records = [a for a in insert["attributes"] if tag_name and a.get("tag") == tag_name and
                   a["owner"] == panel_id["handle"] and a.get("text")]
    tags = {a["text"] for a in tag_records}
    tag_conflict = len(tags) > 1 or bool(tags and any(i["box_tag"] not in tags for i in indices))
    bound = len(indices) == 1 and indices[0].get("row") == row["identity"] and not tag_conflict
    preference = None
    preference_layer = None
    if layout.get("count_rule"):
        ref = layout["count_rule"]
        policy = sources.at(ref)
        if (policy["scope"] == {k:drawing[k] for k in ("project_id","building","snapshot","revision")} and
            policy["interpretation"] == "prefer_visible_bound_count" and policy["citations"]):
            for citation in policy["citations"]:
                text = sources.at(citation)
                require(isinstance(text,dict) and text.get("type") == "TEXT" and
                        text["text"] == citation["expected_text"] and text["text"].strip(), "count rule text mismatch")
            preference_layer = policy["layer_kind"]
            preference = dict(reference=ref,clause=policy["clause"],citations=policy["citations"])
    routes = [route_projection(line,plan,row,facts,bound,
                               preference if preference_layer == line.get("layer_kind") else None,
                               layout["plan_capture"]) for line in inventory["routes"]]
    contract_context = [{"source":ref,"cells":sources.at(ref)} for ref in layout.get("contract_context",[])]
    return {"version":1,"scope":scope,"contract_context":contract_context,"panel":{"identity":panel_id,"definition":insert["definition"],
            "attributes":insert["attributes"],"tag_evidence":tag_records,
            "box_tag":indices[0]["box_tag"] if bound else next(iter(tags)) if len(tags) == 1 else None},
            "configuration_status":"design_index_bound" if bound else "conflicting" if len(indices)>1 or tag_conflict else "candidate","selection_evidence":chain,
            "row":row,"routes":routes,"overlaps":inventory["overlaps"],"observation_sources":[f["source_reference"] for f in facts],
            "unverified_observation_sources":unresolved_facts,
            "reserve":reserve_basis(facts,routes,library),"service_assignment":None,"actual_ports":None,
            "formal_quantity":None,"procurement_quantity":None}
