"""An optional reviewed, mutually exclusive residential design-wire scenario."""
from decimal import Decimal as D, localcontext
from pathlib import Path
import hashlib
import re

import branch_segment_laying as branch
import laying_applicability as laying
from branch_components import levels
from design_budget import exact, total
from dwelling_inventory import require
from route_intervals import authority_bytes, key_of
from slab_sources import decode, load, text

REVIEWS = Path(__file__).resolve().with_name("reviewed-lighting-controls")
SCENARIO = "lighting_control_A"
# Project decision text, not a source of amounts or a substitute for a route review.
DECISION = "ccec2bf99b894e7c50388c9d1bb5a9139f0a81ad200e61e4e75dfe57fd0fc999"
EVENTS = ("switch_drop", "lamp_drop", "slab", "explicit_vertical",
          "included_3d", "gap", "wall_extra", "other_vertical")


def checked(base, pin):
    require(set(pin) == {"path", "sha256"} and text(pin["path"]), "invalid source pin")
    data = (base / pin["path"]).read_bytes()
    require(hashlib.sha256(data).hexdigest() == pin["sha256"], "changed control source")
    return data


def check_route(row, segment, scope):
    study, material = segment["study"], row["native_material"]
    ends = {e["kind"]: e["identity"] for e in segment["ends"]}
    refs = study["references"]
    require(row["identity"] == scope["route"] == segment["identity"]
            and row["full_body"] and row["layer"] == "lighting"
            and row["category"] == "switch_drop" and row["classification"] == "partial"
            and row["horizontal_wire_m"] is not None and row["path_m"] is row["vertical_choice"] is None
            and scope["use"] == "residential_lighting_control" and segment["kind"] == "lamp_switch"
            and ends["light_switch"] == refs["switch"] == scope["switch"] == row["vertical_sources"]["device"]
            and len(ends) == 2 and ends.get("ordinary_lamp", ends.get("wet_lamp")) == refs["lamp"] == scope["lamp"]
            and study["side"] == scope["side"] and study["vertical_sources"] == row["vertical_sources"],
            "ineligible control branch or endpoint")
    raw = segment["native"]
    require(raw["methods"] == ["FC"] and raw["source"] == "entity_xdata" and raw["status"] == "observed"
            and material["laying"] == "FC" and scope["method"] == "background_FC_only"
            and not segment["notes"] and not segment["exclusions"]
            and set(segment["holds"]) <= {"unmapped_laying_text"}
            and not segment["direct_check"]["conflicts"] and segment["direct_check"]["member"] is None,
            "conflicting, special or unbound laying method")
    path = segment["native_path"]
    require(len(path["v"]) == 2 and not any(path["bulges"]) and path["v"][0][2] == path["v"][1][2]
            and not study["holds"] and not study["subtotal_holds"]
            and not segment["slab"]["components"] and segment["slab"]["mode"] == "projection",
            "non-independent or non-planar control path")
    n, basis = row["count"], row["count_basis"]
    require(type(n) is int and n > 0 and (basis == "direct" or basis == "conditional" and row.get("switch_count"))
            and segment["count"] == dict(value=n, basis=basis, evidence=row["count_evidence"],
                                         switch_basis=row.get("switch_count"))
            and segment["conductor"] == [material["wire_type"], material["wire_size"]]
            and material["wire_type"] == row["model"] and material["wire_size"] == f"{n}x{row['section_mm2']}"
            and scope["wire"] == [row["model"], row["section_mm2"], n, basis]
            and scope["extent"] == "wall_to_center_and_one_drop", "incomplete conductor coverage")


def check_general(note):
    # A disposition is not an override for explicit methods, directed notes or exceptions.
    s = laying.compact_text(note)
    require(re.search("保护|潮湿|照明插座|电缆|金属管|管道|导管|楼板内|消防|明敷|暗敷|"
                      "桥架|线槽|开关接线盒|单联单控|明配管|进线|等电位|壁厚|弱电|金属软管", s)
            and not re.search(
        "fc|cc|wc|本段|本线|本回路|支路.*平面|引下|地板|地坪|地面|板底|板下|沿地(?!下室)|不走顶|不走墙|(?<!首层)底板|走地|只许|只允许|灯至开关|开关支路|开关控制|灯具至开关|控制支路|回路.*敷设|管走|改敷|"
        "禁止|不许|不得沿|严禁|不准|禁敷|绕开|不允许|顶板|另走|禁用|墙内|控制线|开关线|"
        "照明.*(?:改|敷设|暗敷|明敷|走|线路)|ceiling|floor|wall|mustnot", s),
        "explicit or conflicting routing instruction")


def check_other_row(item, texts, rows):
    # Require the same-row circuit, purpose and method on another outgoing.
    addr = item["source"]
    line, purpose = (texts.get(item[k]) for k in ("circuit", "purpose"))
    obs = texts.get(addr)
    require(rows and line["drawing_id"] == purpose["drawing_id"] == addr[0]
            and re.fullmatch(r"WL[1-9][0-9]*", line["value"])
            and all(r["circuit"].casefold() != line["value"].casefold() for r in rows)
            and purpose["value"] in ("普通插座+弱电箱电源", "卫生间电源")
            and re.fullmatch(r"(?:FC|CC|BV-[1-9][0-9]*x[0-9.]+-RPE[0-9]+-WC)", obs["value"])
            and line["p"][0] < obs["p"][0] < purpose["p"][0] and line["p"][1] == obs["p"][1]
            and all(r["observations"]["circuit"]["drawing_id"] == addr[0]
                    and abs(purpose["p"][1]-line["p"][1]) < abs(r["observations"]["circuit"]["p"][1]-line["p"][1])/2
                    for r in rows), "no independent system row")


def project_scope(book, dispositions, manifest):
    # The branch reviewer cannot redefine the project's prior corpus or its scope decisions.
    return dict(manifest=manifest, use="residential_lighting_control",
                capture=key_of({k:book[k] for k in ("sheets","rows","legends","templates")}),
                mapping=key_of(dispositions))


def check_project(book, route, dispositions, manifest):
    require(all(item["source"][0] != route["drawing_id"] for item in dispositions),
            "local plan instruction is not general context")
    baseline = decode(authority_bytes(REVIEWS / ("context-" + key_of(manifest) + ".json")))
    require(baseline == project_scope(book, dispositions, manifest), "different project corpus or decisions")


def check_instructions(path, request, route, dispositions):
    """A reviewed disposition only covers one exact captured text in this pinned book."""
    pin = request["catalog"]
    here = (path.parent / pin["path"]).parent
    catalog = load(path.parent, pin)
    project, survey, _, registry, _, book, _ = laying.sources(here, catalog, route)
    require(not book["member"] and not book["rules"] and "purpose" not in catalog,
            "additional circuit or purpose constraints")
    check_project(book, route, dispositions, catalog["manifest"]["sha256"])
    texts = laying.Texts((here/catalog["evidence"]["path"]).parent, book["sheets"],
                         project["drawing"], survey, registry)
    rows = [texts.row(r) for r in book["rows"]]
    seen = set()
    for item in dispositions:
        addr = item["source"]
        key = addr[0], laying.handle(addr[1])
        require(key not in seen and item["quote"] == texts.get(addr)["value"]
                and item["scope"] in ("other_system", "other_circuit", "compatible", "non_route")
                and text(item["reason"]), "unresolved instruction or wrong source")
        if "circuit" in item or "purpose" in item:
            require(item["scope"] == "other_circuit", "wrong disposition")
            check_other_row(item, texts, rows)
        else:
            check_general(item["quote"])
        seen.add(key)
    require(not laying.unmapped_instruction(texts, book, rows, dispositions), "unreviewed design text")


def datum_offset(record, slab, study):
    """Convert structural relative levels into the architectural reference in mm."""
    require(record["structure_scope"] == slab["scope"] and record["design"] == study["datum"]
            and record["projection"] == study["projection_datum"] == slab["scope"]["datum"]
            and record["unit"] == "m" and record["relation"] == "absolute_elevations"
            and text(record["building_source"]), "missing or foreign datum relationship")
    return zero_difference(record)


def zero_difference(record):
    values = []
    for role in ("architectural", "structural", "floor_table"):
        source = record[role]
        require(all(text(source[k]) for k in ("handle", "owner", "snapshot"))
                and isinstance(source["label"], str) and source["label"].strip()
                and source["entities"][source["handle"]]["1"] == source["text"]
                and source["entities"][source["handle"]]["330"] == source["owner"]
                and any(item.get("1") == source["label"] for item in source["entities"].values())
                and re.fullmatch("[0-9a-f]{64}", source["snapshot"])
                and re.fullmatch(r"-?[0-9]{1,6}(?:\.[0-9]{1,6})?", source["value"])
                and "0.000" in source["label"] and "绝对标高" in source["label"]
                and source["value"] == source["text"].strip().split("：")[-1], "missing absolute elevation source")
        values.append(D(source["value"]))
    require(len({(record[k]["snapshot"], record[k]["handle"]) for k in
                 ("architectural", "structural", "floor_table")}) == 3
            and record["floor_table"]["snapshot"] == record["structure_scope"]["structure"]["snapshot"]
            and values[1] == values[2], "unreconciled structural source")
    return (values[1] - values[0]) * 1000


def correspond(native, changed):
    """Match ordered directed crossings, not amounts, hashes or nearest points."""
    def trace(path):
        require(set(path["issues"]) <= {"laying_unconfirmed", "ledger_incomplete"}
                and path["sections"] and path["cumulative_mm"] is not None
                and all(not s["issues"] and s["top_mm"] is not None for s in path["sections"]),
                "unresolved support or path")
        return [(s["segment"], s["slabs"], s["support"], s["left"], s["right"], D(s["top_mm"]))
                for s in path["sections"]]

    require(trace(native) == trace(changed), "different directed slab traversal")
    for path in (native, changed):
        events = path["events"]
        require(len(events) == len({key_of(e["interval"]) for e in events})
                == len({e["event_id"] for e in events}), "ambiguous slab correspondence")
    pairs = []
    rise = D(0)
    for i, (a,b) in enumerate(zip(native["events"], changed["events"], strict=True)):
        require(all(a[k] == b[k] for k in ("before","after","support","sources","from_mm","to_mm")),
                "different transition evidence")
        delta = D(b["to_mm"]) - D(b["from_mm"])
        require(abs(delta) == D(a["absolute_mm"]) == D(b["absolute_mm"]), "inconsistent step")
        rise += abs(delta)
        pairs.append(dict(order=i, native=a, selected=b, direction=str(delta),
                          owner="wall_to_center", included_mm=str(abs(delta))))
    require(rise == D(native["cumulative_mm"]) == D(changed["cumulative_mm"]), "inconsistent elevation sum")
    return pairs, rise


def verify_anchor(base, anchor):
    """Compare the scoped text members and owning insert with their frozen DXF capture."""
    drawing = dict(path=anchor["drawing"], sha256=anchor["snapshot"])
    checked(base, drawing)
    capture = decode(checked(base, anchor["capture"]))
    source = capture.get("origin") or dict(path=capture["source"], sha256=capture["sha256"])
    require(source == drawing and capture.get("derivative_sha256", anchor["derived"]["sha256"])
            == anchor["derived"]["sha256"], "foreign drawing derivative")
    raw = checked(base, anchor["derived"]).decode("utf-8").splitlines()
    expected = anchor["entities"]
    found = {}
    current = {}
    for code, val in zip(raw[::2], raw[1::2], strict=True):
        code = code.strip()
        if code == "0":
            current = {}
        if code == "5" and "5" not in current and val in expected:
            require(val not in found, "duplicate datum object")
            found[val] = current
        if code in ("1","3"):
            val = re.sub(r"\\U\+([a-fA-F0-9]{4})", lambda m: chr(int(m[1],16)), val)
        if code in ("0","1","2","5","8","10","20","30","40","41","42","50","330"):
            current.setdefault(code, val)
    require(found == expected and found.get(anchor["instance"],{}).get("0") == "INSERT"
            and found[anchor["handle"]]["0"] == "TEXT", "different archived datum instance")


def verify_floor(datum):
    floor = datum["floor_evidence"]
    require(type(floor["floor"]) is int and str(floor["floor"]) == datum["structure_scope"]["floor"]
            and str(floor["floor"]+1) == datum["structure_scope"]["slab_level"]
            and floor["architectural_level_label"]["raw"] == str(floor["floor"])+"F", "wrong design floor")
    finish = floor["architectural_reference"]
    table = datum["floor_table"]["entities"]
    cells = floor["structural_table_cells"]
    require(all(table[c["handle"]]["1"] == c["raw"] and table[c["handle"]]["330"]
                == datum["floor_table"]["owner"] for c in cells)
            and cells[0]["raw"] == str(floor["floor"]) and len(cells) == 3
            and D(cells[2]["raw"]) - D(cells[1]["raw"]) == D(floor["structural_height_m"])
            and D(finish["raw"]) - D(cells[1]["raw"]) == D(floor["nominal_difference_m"])
            and cells[-1]["raw"] == datum["top_fact"]["evidence"][0]["expected"]
            and datum["top_fact"]["unit"] == datum["finish_fact"]["unit"] == "m"
            and finish["raw"] == datum["finish_fact"]["evidence"][0]["expected"]
            and finish["handle"] in datum["finish_fact"]["evidence"][0]["path"],
            "different building or floor reference")


def ledger(identity, pairs, slabs, drop):
    reverse = identity["end"] == "start"
    events = {k: [] for k in EVENTS}
    for i,p in enumerate(reversed(pairs) if reverse else pairs):
        event = p["selected"]
        before, after = event["before"], event["after"]
        change = D(p["direction"])
        if reverse:
            before, after, change = after, before, -change
        events["slab"].append(dict(p, before=before, after=after, order=i, direction=str(change),
                                   owner="CC_lamp_to_wall", accounting="counted_once"))
    events["switch_drop"].append(dict(order=len(pairs), direction="ceiling_to_switch", owner="WC",
                                      before=slabs, after=identity.get("switch"), included_mm=str(drop),
                                      accounting="counted_once"))
    return dict(identity=identity, by_kind=events)


def check_history(base, pins, route, scope, manifest):
    """Check the signed inventory, including earlier measurement and alternate scenarios."""
    seen = set()
    for pin in pins:
        output = decode(checked(base, pin))
        row, = (r for r in output["rows"] if r["identity"] == route)
        require(output["scope"] == scope and output["inputs"]["manifest"] == manifest
                and output["kind"] == "unissued_residential_design_budget"
                and row["classification"] != "complete" and row["vertical_choice"] is None
                and row["wire_m"] is row["path_m"] is None and not row.get("control")
                and all(route not in g["routes"] for g in output.get("measurement", {}).get("groups", []))
                and pin["sha256"] not in seen, "unreconciled prior budget or event")
        seen.add(pin["sha256"])
    require(seen, "missing history inventory")


def empty_inventory(inventory):
    require(inventory == {k: "not_included" for k in EVENTS}, "missing or occupied vertical event")


def admit(review, digest, view, inputs, rows):
    require(set(review) == {"version","kind","manifest","scope","request","branch","decision","datum",
                            "dispositions","inventory","histories","reviewer"}
            and type(review["version"]) is int and review["version"] == 1
            and review["kind"] == SCENARIO and text(review["reviewer"])
            and key_of(review["scope"]) == key_of(view["scope"]) and review["manifest"] == inputs["manifest"]
            and "measurement_policy" not in view, "foreign or conflicting control review")
    base = REVIEWS
    decision = checked(base, review["decision"]).decode("utf-8-sig")
    require(review["decision"]["sha256"] == DECISION and "从灯心沿顶板计算至开关贴墙位置" in decision and "按这个口径做预算" in decision,
            "missing user decision")
    scope = review["branch"]
    route = scope["route"]
    row, = (r for r in rows if r["identity"] == route)
    ref = review["request"]
    request = decode(checked(base, ref))
    path = base / ref["path"]
    prior = load(path.parent, request["study"]["view"])
    def fixed(v):
        return {k: x for k,x in v.items() if k not in ("wire_combination","paired_gap","lighting_control")}
    require("lighting_control" not in prior and key_of(fixed(prior)) == key_of(fixed(view))
            and ("paired_gap" in prior) == ("paired_gap" in view)
            and (not prior.get("wire_combination") or view.get("wire_combination")),
            "different inventory or missing combination")
    datum = decode(checked(base, review["datum"]))
    offset = zero_difference(datum)
    segment = branch.evaluate(path.parent, request, route, offset_mm=offset)
    require(segment["sources"]["manifest"]["sha256"] == inputs["manifest"]
            and segment["native_sha256"] == request["native_sha256"]
            and not any(segment["grants"].values()), "different source or authorization")
    check_route(row, segment, scope)
    check_instructions(path, request, route, review["dispositions"])
    check_history(base, review["histories"], route, view["scope"], inputs["manifest"])
    study, slab = segment["study"], segment["slab"]
    changed = study["projection"]
    require(offset == datum_offset(datum, slab, study), "foreign projection frame")
    for role in ("architectural","structural","floor_table"):
        anchor = datum[role]
        verify_anchor((base / review["datum"]["path"]).parent, anchor)
    verify_floor(datum)
    name, top, finish, height, side = levels(row, row["vertical_sources"], study["references"]["mount"])
    index = 0 if row["vertical_sources"]["end"] == "start" else -1
    start = changed["sections"][index]
    require(name == study["datum"] and side == study["side"] and datum["side"] == side
            and datum["route"] == route and datum["installation"] == scope["switch"]
            and datum["mount"] == study["references"]["mount"]
            and datum["installation_zone"] == start["slabs"]
            and datum["support"] == start["support"]
            and datum["top_fact"] == row["vertical_sources"]["facts"][row["vertical_alternatives"][0]["inputs"]["top"]]
            and datum["finish_fact"] == row["vertical_sources"]["facts"][row["vertical_alternatives"][0]["inputs"]["finish"]]
            and top == D(start["top_mm"]) + offset and top > finish + height,
            "unbound switch level or side")
    empty_inventory(review["inventory"])
    # Recompute components; no trial subtotal, proxy, or native horizontal addend.
    drop = top - finish - height
    h = exact(study["horizontal_mm"], D("0.001"))
    drop_m = exact(drop, D("0.001"))
    identity = dict(route=route, scenario=SCENARIO, switch=scope["switch"], lamp=scope["lamp"],
                    end=row["vertical_sources"]["end"], review=digest, source=ref,
                    native=segment["native_sha256"], reference=key_of(study["references"]),
                    scope=slab["scope"])
    control = dict(identity=identity, decision=review["decision"], raw=segment["native"],
                   system=segment["system_comparison"], dispositions=review["dispositions"],
                   sources=segment["sources"], datum=review["datum"], side=side,
                   risks=study["risks"], wire_basis=scope["wire"], references=study["references"],
                   native_horizontal_m=row["horizontal_m"], horizontal_m=h, horizontal_wire_m=exact(h,row["count"]),
                   switch=study["wall"]["position"], center=study["lamp_center"], top_mm=str(top),
                   finish_mm=str(finish), mount_mm=str(height), conditional_drop_m=drop_m,
                   histories=review["histories"], inventory=review["inventory"],
                   native_sections=slab["sections"], sections=changed["sections"],
                   issues=sorted((set(slab["issues"]) | set(changed["issues"])) -
                                 {"laying_unconfirmed","ledger_incomplete"}),
                   rise_m=None, events=None, construction=None, procurement=None, actual_circuit=None)
    row["control"] = control
    if control["issues"] or start["support"]:
        row["reasons"].append("方案 A 支承或板顶未决，水平与引下仅供独立研究")
        return
    pairs, rise = correspond(slab, changed)
    events = ledger(identity, pairs, start["slabs"], drop)
    rise_m = exact(rise, D("0.001"))
    length = total([h,drop_m,rise_m])
    control.update(rise_m=rise_m, events=events,
                   selection=dict(id=SCENARIO, datum=name, purpose="candidate", status="conditional",
                                  conditional_path_m=length))
    row.update(vertical_choice=SCENARIO, classification="complete", path_m=length,
               wire_m=exact(length,row["count"]), reasons=[], inputs_compatible=True,
               wire_hypothesis="方案 A，灯心沿顶板至贴墙点，沿墙一次引下，板顶逐次升降",
               formula="W = (H_wall_center + Σ|ΔZ_top| + Z_top − Z_finish − H_mount) × N")


def apply(view, inputs, rows):
    digest = view["lighting_control"]
    require(isinstance(digest,str) and re.fullmatch("[0-9a-f]{64}", digest), "invalid control review")
    data = authority_bytes(REVIEWS / (digest + ".json"))
    require(hashlib.sha256(data).hexdigest() == digest, "changed control review")
    try:
        with localcontext() as ctx:
            ctx.prec = 80
            admit(decode(data), digest, view, inputs, rows)
    except (KeyError, TypeError, IndexError, ArithmeticError, AttributeError) as exc:
        raise ValueError("invalid control evidence") from exc
