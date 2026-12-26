"""An optional reviewed, mutually exclusive residential design-wire scenario."""
from decimal import Decimal as D, localcontext
from pathlib import Path
import hashlib
import re
import unicodedata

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
    overlap = "allocation" in segment
    require(row["identity"] == scope["route"] == segment["identity"]
            and row["full_body"] and row["layer"] == "lighting"
            and row["category"] == "switch_drop" and row["classification"] == ("competing" if overlap or "explicit_count" in row else "partial")
            and (overlap or row["horizontal_wire_m"] is not None) and row["path_m"] is row["vertical_choice"] is None
            and scope["use"] == "residential_lighting_control" and segment["kind"] == "lamp_switch"
            and ends["light_switch"] == refs["switch"] == scope["switch"] == row["vertical_sources"]["device"]
            and len(ends) == 2 and ends.get("ordinary_lamp", ends.get("wet_lamp")) == refs["lamp"] == scope["lamp"]
            and study["side"] == scope["side"] and study["vertical_sources"] == row["vertical_sources"],
            "ineligible control branch or endpoint")
    raw = segment["native"]
    require(raw["methods"] == ["FC"] and raw["source"] == "entity_xdata" and raw["status"] == "observed"
            and material["laying"] == "FC" and scope["method"] == "background_FC_only"
            and not segment["notes"] and not segment["exclusions"]
            and set(segment["holds"]) <= ({"unmapped_laying_text","independent_geometry_hold"} if overlap else {"unmapped_laying_text"})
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
            and material["wire_type"] == row["model"] and material["wire_size"] == f"{row.get('explicit_count',{}).get('background',n)}x{row['section_mm2']}"
            and scope["wire"] == [row["model"], row["section_mm2"], n, basis]
            and scope["extent"] == "wall_to_center_and_one_drop", "incomplete conductor coverage")


# The project disposition covers its own background, never a second instruction.
LAMP_TAIL = re.compile(r"灯具(?:吸)?吊顶安装时从接线盒至灯具的导线穿(?:金属)?软管?")


def directed_route(s):
    # A luminaire installation note is not a direction for the switch run.
    s = LAMP_TAIL.sub("", s)
    lamp = re.search(r"灯|照明|lighting|luminaire", s)
    switch = re.search(r"开关|[单双多一二三]联[单双]控|switch", s)
    if lamp and switch:
        # Only pure count notation / its heading, never a routing suffix.
        return not re.fullmatch(
            r"(?:[0-9]*照明线路的导线根数可以标明开关与灯具的控制逻辑关系也可直接在照明平面图中标明导线根数如下"
            r"|除灯具[到至][单双]联[单双]控开关(?:接线盒内无npe线)?代表[1-9][0-9]*根外均代表[1-9][0-9]*根线)", s)
    if re.search(r"灯控|开关(?:控制|回路|支路|线路)|控制支路", s):
        return True
    subject = lamp or switch or re.search(r"控制(?!箱)|住宅(?!表柜|负荷变电所)|住户|户内|支线", s)
    return subject and re.search(
        r"敷|(?<!照)明[装配走设线管布]|暗[配走设埋布装]|外露|裸露|隐蔽|埋设|吊顶|梁底|线槽|桥架|"
        r"走|沿|穿墙|穿金属管|埋管|架空|贴壁|墙外|明铺|明管|管路|导管|地沟|竖井|管道|配管|布设|管线|天花|贴墙|墙表|吊架|夹层|暗藏|地埋|布线|穿管|exposed|surface|conceal|conduit|trunking", s)


def contrary_method(s):
    # Standalone method prescriptions are unsafe even if the subject was on
    # another line. Conditional protective provisions are not prescriptions.
    method = re.sub(r"矿物绝缘(?:类不燃性)?电缆时可(?:在竖井内|直接)明敷", "", s)
    method = re.sub(r"[明暗]敷时", "", LAMP_TAIL.sub("", method))
    method = re.sub(r"明配管穿越(?:结构)?墙体(?:和楼板)?时", "", method)
    return (re.search(r"(?<!照)明[敷铺配装走设布挂穿线管]|贴墙|墙表|天花|表面安装|贴壁|架空|墙外|外露|裸露|"
                      r"表面敷|exposed|conceal|surfacemount", method)
            or (re.search(r"不(?!同|燃|超过|小于|大于|限于|穿金属导管或采用封闭式金属槽盒保护)|勿|禁|取消|"
                          r"仅|只准|只能|一律|统一|必须|强制|改走|改用|改成|限于|须走|指定|全部|一概|只可|只经", s)
                and re.search(r"暗|隐蔽|埋设|改道|吊顶|沿梁|经由|走|桥架|线槽|地埋|夹层|槽盒|布设", method)))


# Positive forms only. A disposition label never exempts free text. Unknown
# wordings, incomplete method conditions and extra clauses require review.
OPEN_OPTION = "明敷时穿金属线槽或"
OPEN_TAIL = "金属电线管沿梁底或吊顶内敷设"
PROTECTION = (
    r"(?:(?:电气)?管线暗敷于)?楼板内应分散布置(?:在交叉处采用线盒等措施)?",
    r"明配管穿越(?:结构)?墙体(?:和楼板)?时应(?:配合土建施工)?预埋套管",
    r"(?:导管)?保护层厚度不(?:应|得|宜)?小于[0-9]+mm",
    r"暗敷时应穿管(?:金属管)?并应敷设在不燃性结构内且保护层厚度不应小于[0-9]+mm",
    r"明敷时(?:包括敷设在吊顶内)?应穿金属导管或采用封闭式金属槽盒保护(?:金属导管或封闭式金属槽盒应)?",
    r"从竖井至末端线路暗敷于楼板时穿(?:pvc|pc)管" + OPEN_OPTION + OPEN_TAIL,
    r"采取防火保护措施", r"线路长度超过[0-9]+m或弯曲较多时应在适当位",
    r"与卫生间无关的线缆和导管不得进入或穿过卫生间", LAMP_TAIL.pattern,
    r"管保护金属软管长度不宜大于[0-9]+m应急照明还需刷防火涂料",
    r"应设剩余电流保护装置(?:剩余电流保护装置选用电子式)?",
    r"所有潮湿场所(?:包括不限于厨房卫生间等)?灯具选用密闭型(?:所有室外的灯具接线盒均应采用密闭型防)?",
)
OTHER_SUPPLIES = (
    r"(?:普通|消防)?电缆(?:采用梯架|沿(?:地下室)?电缆托盘)敷设",
    r"电缆从变配电所沿地下室电缆托盘引至本楼栋负[一二三]层竖井后普通电缆沿电缆托盘敷设",
    r"住宅表柜的进线电缆由住宅负荷变电所采用专用托盘敷设(?:进入单元电井后与非消防电缆共托盘敷设)?",
    r"竖井的井壁上安装的(?:集中电表箱|配电箱|或?控制箱)+等箱体的进线与出线均应穿可弯曲金属导管或钢管保护",
    r"(?:消防配电线路|当)采用矿物绝缘(?:类不燃性)?电缆时可(?:在竖井内|直接)明敷",
    r"矿物绝缘电缆与其他配电线路敷设", r"在同一竖井内时分别布置在电缆井沟的两侧",
    r"消防配电线路应满足火灾时连续供电的需要其敷设应符合下列规定",
    r"有防火保护的金属管或有防火保护的封闭式金属线槽主供电缆备用电缆分设在不同防火分隔内敷设",
    r"当采用阻燃或耐火电缆并敷设在电缆井沟内时可不穿金属导管或采用封闭式金属槽盒保护",
    r"(?:置加装过线箱盒)?电缆桥架(?:线槽)?与风道交叉时上返绕行并保证检修时能顺利打开盖板",
    r"卫生间设辅助等电位联结leb箱原则上在洗手盆台下墙上暗装底边离地[0-9]+米",
    r"照明插座分别由不同支路供电", r"住户配电箱除壁挂空调插座外其它插座回路卫生间独立用电回路均",
    r"消防电缆应采用", r"竖井内", r"其引出线见大样图",
)
MATERIAL_NOTES = (
    r"楼板内暗埋导管直径不超过楼板厚度的[0-9]+管道重叠不超过[一二两三]层",
    r"(?:本工程)?桥架及线槽均为热镀锌",
    r"埋设于地下或混凝土楼板内的pvc管应采用中型管材(?:又可简称pc管)?(?:制作工艺应符合jgt[0-9]+等国家标准)?",
    r"本工程弱电线缆(?:包括火灾自动报警系统等)?穿金属导管可弯曲金属导管暗敷设时需满足",
    r"所暗敷及直埋素土时应采用管壁厚度不小于[0-9]+mm的热镀锌钢导管",
    r"在以上敷设区域图纸中标注的jdg",
    r"gb[0-9]+第[0-9]+条第[0-9]+款的要求导管在地下室各层首层底板屋面板出屋面的墙体和潮湿场",
    r"pvc等管均应在施工时改为管内径一致的sc管壁厚不小[0-9]+mm如果图中标注有不一致时施工时以本条",
    r"说明要求严格执行", r"(?:非潮湿区域)?采用金属导管布线时其壁厚不应小于[0-9]+mm",
)
BACKGROUND = re.compile("|".join(PROTECTION + OTHER_SUPPLIES + MATERIAL_NOTES + (
    r"除灯具[到至][单双]联[单双]控开关(?:接线盒内无npe线)?代表[1-9][0-9]*根外均代表[1-9][0-9]*根线",
)))


def check_general(note):
    s = laying.compact_text(note)
    require(not directed_route(s) and not contrary_method(s), "explicit or conflicting routing instruction")
    # Only strip a leading section number. Compact punctuation within a
    # clause, never drop an unrecognised neighbour of a protective clause.
    raw = unicodedata.normalize("NFKC", note)
    raw = re.sub(r"^\s*\d+(?:\.\d+)+\.?\s*", "", raw)
    parts = [laying.compact_text(x) for x in re.split("[。;]", raw) if x.strip()]
    require(parts and all(BACKGROUND.fullmatch(x) for x in parts), "unresolved routing instruction")


def check_backgrounds(items, texts):
    # A wrapped drawing note can qualify a method only across the unique
    # next line on the same sheet. A disposition or list order cannot join it.
    links = {}
    for key, item in items.items():
        s = laying.compact_text(item["quote"])
        if not s.endswith((OPEN_OPTION, "楼板内暗埋导管")):
            continue
        x, y = texts.values[key]["p"]
        page = {addr: e["p"] for addr, e in texts.values.items() if addr[0] == key[0]}
        below = [v for _, v in page.values() if v < y]
        require(below and sum(v == y for _, v in page.values()) == 1, "missing or ambiguous line")
        z = max(below)
        tail = one((a for a, (_, v) in page.items() if v == z), "ambiguous continuation")
        # No skipping other columns. Bound drift by local line spacing too.
        spacing = min([y-z] + [min(abs(v-y), abs(v-z)) for _, v in page.values() if v not in (y, z)])
        start = OPEN_TAIL if s.endswith(OPEN_OPTION) else "直径不超过"
        require(tail in items and abs(page[tail][0]-x) < spacing
                and items[tail]["scope"] == item["scope"]
                and laying.compact_text(items[tail]["quote"]).startswith(start),
                "unproven routing instruction continuation")
        links[key] = tail
    for key in items.keys() - set(links.values()):
        note = items[key]["quote"]
        while key in links:  # strictly descending on the sheet
            key = links[key]
            note += items[key]["quote"]
        check_general(note)


def check_other_row(item, texts, rows, neighbours=()):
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
            and all(abs(purpose["p"][1]-line["p"][1]) < abs(purpose["p"][1]-e["p"][1])
                    for e in neighbours if e["drawing_id"] == addr[0] and e is not line
                    and re.fullmatch(r"wl[1-9][0-9]*", laying.compact_text(e["value"])))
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
    seen, backgrounds = set(), {}
    for item in dispositions:
        addr = item["source"]
        key = addr[0], laying.handle(addr[1])
        require(key not in seen and item["quote"] == texts.get(addr)["value"]
                and item["scope"] in ("other_system", "other_circuit", "compatible", "non_route")
                and text(item["reason"]), "unresolved instruction or wrong source")
        if "circuit" in item or "purpose" in item:
            require(item["scope"] == "other_circuit", "wrong disposition")
            check_other_row(item, texts, rows, texts.values.values())
        else:
            backgrounds[key] = item
        seen.add(key)
    check_backgrounds(backgrounds, texts)
    # Unassigned text may also name a route without generic directive cues.
    for key, item in texts.values.items():
        s = laying.compact_text(item["value"])
        require(not directed_route(s) and not contrary_method(s), "directed routing instruction")
        if key not in seen:
            # Equipotential bonding and earthing do not specify conduit routing.
            rest = re.sub(r"所有金属管道金属构件应与leb可靠连接|金属外壳均与pe专用保护线可靠连接", "|", s)
            require(not re.search(r"导管|配管|线管|管线|管路|管道|配线|预埋|埋入|梁[底下]|吊架|天棚下|地沟内|"
                                  r"所有|任何|各类|各种|一切|全[部体]|均|一律|统一|皆|必须|仅限|严令", rest),
                    "unreviewed conduit instruction")
    require(not laying.unmapped_instruction(texts, book, rows, dispositions), "unreviewed design text")


def datum_offset(record, slab, study):
    """Convert structural relative levels into the architectural reference in mm."""
    require(record["structure_scope"] == slab["scope"] and record["design"] == study["datum"]
            and record["projection"] == study["projection_datum"] == slab["scope"]["datum"]
            and record["unit"] == "m" and record["relation"] == "absolute_elevations"
            and text(record["building_source"]), "missing or foreign datum relationship")
    return zero_difference(record)


def building_number(name):
    match = re.fullmatch(r"([1-9][0-9]*)(?:#|号)(?:住宅)?楼", name)
    require(match, "unsupported building reference")
    return match[1]


def zero_label(source, role, scope):
    # Read the ENTIRE assertion. In particular a section number needs a
    # separator, and a separate fill must not overwrite an inline value.
    raw = source["label"]
    label = unicodedata.normalize("NFC", raw).translate(
        str.maketrans("０１２３４５６７８９．＋－：＃", "0123456789.+-:#"))
    label = re.sub(r"^\s*[1-9][0-9]?\.[1-9][0-9]?\s+(?=本工程|本子项)", "", label)
    label = re.sub(r"\s+", "", label).replace("%%P", "±").replace("%%p", "±")
    prefix = {"architectural": r"(?:本子项|本工程)?(?:建筑)?",
              "structural": r"(?:本子项|本工程)?(?:结构)?",
              "floor_table": r"(?:(?P<number>[1-9][0-9]*)(?:#楼?|号楼))?"}[role]
    suffix = r"(?:±|\+/-|[+-])?0\.000(?:标高)?(?:相当于|对应|等于)?绝对标高:?"
    match = re.fullmatch(prefix + suffix + r"(?P<fill>-?[0-9]+(?:\.[0-9]+)?)?(?:米|m)?[。;；]?", label)
    require(match, "invalid zero datum statement")
    if role == "floor_table" and match["number"]:
        require(match["number"] == building_number(scope["building"]), "wrong datum building")
    if match["fill"] is not None:
        require(role == "floor_table" and match["fill"] == source["value"] and raw == source["text"],
                "inconsistent inline zero datum")
    else:
        require(source["text"].strip() == source["value"], "wrong absolute elevation fill")


def zero_difference(record):
    values = []
    for role in ("architectural", "structural", "floor_table"):
        source = record[role]
        require(all(text(source[k]) for k in ("handle", "owner", "snapshot"))
                and isinstance(source["label"], str) and source["label"].strip()
                and source["entities"][source["handle"]]["1"] == source["text"]
                and source["entities"][source["handle"]]["330"] == source["owner"]
                and re.fullmatch("[0-9a-f]{64}", source["snapshot"])
                and re.fullmatch(r"-?[0-9]{1,6}(?:\.[0-9]{1,6})?", source["value"])
                and sum(item.get("1") == source["label"] for item in source["entities"].values()) == 1,
                "missing absolute elevation source")
        zero_label(source, role, record["structure_scope"])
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


def one(items, reason):
    items = list(items)
    require(len(items) == 1, reason)
    return items[0]


def check_placement(anchor, role, blocks):
    entities = anchor["entities"]
    def entity(h, kind):
        e = entities[h]
        require(e["0"] == kind and e["5"] == h, "wrong datum object type")
        return e

    def insertion(e, owner):
        require(e["2"] == blocks[owner] and e.get("50","0.0") in ("0.0","0")
                and all(D(e.get(k,"1")) == 1 for k in ("41","42","43")),
                "wrong datum block instance")

    value = entity(anchor["handle"], "TEXT")
    instance = entity(anchor["instance"], "INSERT")
    label = one((e for e in entities.values() if e.get("1") == anchor["label"]), "ambiguous zero label")
    if role == "floor_table":
        insertion(instance, value["330"])
        require(label is value and blocks[instance["330"]].upper() == "*MODEL_SPACE",
                "foreign table instance")
        return
    if role == "architectural":
        insertion(instance, value["330"])
        cell = entity(label["330"], "INSERT")
        require(label["0"] == "ATTRIB" and label["2"] == "NOTE", "wrong architectural note")
        parent = one((e for e in entities.values() if e["0"] == "INSERT" and e["2"] == blocks[cell["330"]]),
                     "ambiguous note insertion")
        insertion(parent, cell["330"])
        require(parent["330"] == instance["330"], "disconnected datum inserts")
        root = one((e for e in entities.values() if e["0"] == "INSERT" and e["2"] == blocks[parent["330"]]),
                   "missing common datum insertion")
        insertion(root, parent["330"])
        require(blocks[root["330"]].upper() == "*MODEL_SPACE", "foreign datum context")
        left, right = parent, instance  # ATTRIB position already includes its cell insertion
    else:
        require(label["0"] == "TEXT" and instance["330"] == value["330"]
                and blocks[value["330"]].upper() == "*MODEL_SPACE", "foreign structural fill")
        insertion(instance, label["330"])
        root, left, right = instance, instance, {}
    points = [[D(e[k])+D(offset.get(k,"0")) for k in ("10","20")]
              for e, offset in ((label, left), (value, right))]
    (x0, y0), (x1, y1) = points
    require(x1 > x0 and abs(y1-y0) < min(D(value["40"]), D(label["40"])), "datum fill off row")
    return root, points


def check_sheet(anchor, role, scope, capture, layout, frames, placement):
    entities = anchor["entities"]
    def matches(frame):
        return frame["子项名称"] == scope["building"] and frame["版本"] == scope["revision"]

    def sheet_match(e):
        if e.get("0") != "ATTRIB" or e.get("2") != "图号":
            return False
        frame = frames[e["330"]]
        if role == "floor_table":
            return e["1"] == scope["structure"]["drawing_id"]
        if role == "architectural":
            return e["1"].startswith("AW-") and re.fullmatch(r"建[施筑]设计说明(?:（一）|\(一\))", frame["图名"])
        return e["1"].startswith("SW-") and frame["图名"].startswith("结构设计总说明")

    sheets = [e for e in entities.values() if sheet_match(e)]
    if role == "structural":
        vp = one((layout[e["5"]] for e in entities.values() if e["0"] == "VIEWPORT"),
                 "missing or ambiguous note viewport")
        sheets = [e for e in sheets if layout[e["330"]]["330"] == vp["330"]]
        require(D(vp["51"]) == 0 and int(vp["69"]) > 1, "unsupported note viewport")
        height = D(vp["45"])
        for point in placement[1]:
            for i, span in enumerate((height*D(vp["40"])/D(vp["41"]), height)):
                center = D(vp[str(12+10*i)]) + D(vp[str(17+10*i)])
                require(abs(point[i]-center) < span/2, "datum outside note viewport")
    sheet = one(sheets, "unresolved datum sheet")
    ref = sheet["330"]
    require(matches(frames[ref]), "wrong building or revision")
    if role != "structural":
        frame = one((f for f in capture["frames"] if f["handle"] == ref), "missing captured frame")
        require(matches(frame["attrs"]) and frame["attrs"]["图号"] == sheet["1"], "wrong captured frame")
    if role == "architectural":
        # V1 supports the first architectural note sheet only. Check its
        # uniqueness across the pinned derivative, not the submitted subset.
        refs = [h for h, f in frames.items() if f.get("图名") == frames[ref]["图名"]
                and f.get("子项名称") == scope["building"] and f.get("版本") == scope["revision"]]
        require(refs == [ref] and frame["attrs"]["图名"] == frames[ref]["图名"],
                "ambiguous architectural note sheet")
        root, points = placement
        require(root["330"] == layout[ref]["330"] and ref in entities, "different plan owners")
        # This capture uses an unrotated rectangular spatial filter with an
        # identity transform. No extrapolation to other inserts or clips.
        link = layout[root["5"]]
        for kind in ("DICTIONARY", "DICTIONARY", "SPATIAL_FILTER"):
            parent = link
            link = layout[parent["360"]]
            require(link["0"] == kind and link["330"] == parent["5"], "broken clipping chain")
        require(int(link["70"]) == 2 and int(link["71"]) == 1 and
                list(map(D,link["40"][:12])) == [1,0,0,0,0,1,0,0,0,0,1,0], "unsupported note clip")
        for x, y in points:
            for k, v in (("10", x), ("20", y)):
                lo, hi = sorted(map(D, link[k]))
                require(lo < v < hi, "datum outside selected insert")
        for field in ("label", "text"):
            item = one((e for e in entities.values() if e.get("1")==anchor[field]), "ambiguous note field")
            row = one((r for r in capture["rows"] if r["h"] == item["5"]), "missing datum observation")
            require(row["text"] == item["1"] and row["insert"] == (item["330"] if field=="label" else None),
                    "foreign architectural observation")


def verify_anchor(base, anchor, role, scope):
    """Compare the scoped text members and owning insert with their frozen DXF capture."""
    drawing = dict(path=anchor["drawing"], sha256=anchor["snapshot"])
    checked(base, drawing)
    capture = decode(checked(base, anchor["capture"]))
    if role == "architectural":
        require(capture["source"] == drawing["path"] and capture["sha256"] == capture["after_sha256"]
                == drawing["sha256"] and capture["conversion_exit"] == 0, "failed note conversion")
    else:
        # The archived floor plan was reused without a conversion run; its
        # derivative is independently pinned in the vertical source inventory.
        require(capture["origin"] == drawing and capture["dwg_after"] == drawing["sha256"]
                and capture["derivative_sha256"] == anchor["derived"]["sha256"]
                and capture["converter_exit"] in ((0, None) if role == "floor_table" else (0,))
                and capture["records"], "foreign or failed drawing derivative")
    from contact_reuse import datum_index
    expected = anchor["entities"]
    found, blocks, frames, layout = datum_index(datum_tables, checked(base,anchor["derived"]),list(expected))
    require(found == expected, "different archived datum instance")
    placement = check_placement(anchor, role, blocks)
    check_sheet(anchor, role, scope, capture, layout, frames, placement)


def datum_tables(data, expected):
    from branch_purpose import _handle
    expected = set(expected)
    names = {_handle(k): k for k in expected}
    require(len(names)==len(expected),"duplicate datum name")
    raw = data.decode("utf-8").splitlines()
    found, blocks, frames, layout = {}, {}, {}, {}
    current = {}
    extra = {}
    for code, val in zip(raw[::2], raw[1::2], strict=True):
        code = code.strip()
        if code == "0":
            current, extra = {}, {}
        if code == "5" and "5" not in current:
            if val and val.strip("0") and _handle(val) in names:
                require(val in expected and val not in found, "duplicate datum object")
                found[val] = current
            if current.get("0") in ("VIEWPORT", "INSERT", "SPATIAL_FILTER", "DICTIONARY"):
                layout[val] = extra
        if code in ("1","3"):
            val = re.sub(r"\\U\+([a-fA-F0-9]{4})", lambda m: chr(int(m[1],16)), val)
        if code in ("0","1","2","5","8","10","20","30","40","41","42","50","330"):
            current.setdefault(code, val)
        if current.get("0") == "SPATIAL_FILTER" and code in ("10","20","40"):
            extra.setdefault(code,[]).append(val)
        else:
            extra.setdefault(code, val)
        if code == "2" and current.get("0") == "BLOCK_RECORD":
            blocks[current["5"]] = val
        if code == "2" and current.get("0") == "ATTRIB" and val in ("图号","图名","子项名称","版本"):
            frame = frames.setdefault(current["330"], {})
            require(val not in frame, "duplicate frame field")
            frame[val] = current["1"]
    return found, blocks, frames, layout


def check_level_sources(datum, view, inputs):
    # Re-open the *independent* sources already selected for the vertical
    # facts. A new control digest cannot redefine a floor row or DWG role.
    from local_vertical import AXIS_REVIEWS, sourced

    digest = view["budget_axes"]
    require(re.fullmatch("[0-9a-f]{64}", digest), "invalid vertical review")
    data = authority_bytes(AXIS_REVIEWS / (digest + ".json"))
    require(hashlib.sha256(data).hexdigest() == digest, "changed vertical review")
    review = decode(data)
    scope = datum["structure_scope"]
    require(review["kind"] == "design_budget_axes" and review["scope"] == view["scope"]
            and review["manifest_sha256"] == inputs["manifest"]
            and all(scope[k] == view["scope"][k] for k in ("identity","floor","building","dwelling")),
            "foreign datum scope")
    top, finish = (datum[k]["evidence"][0] for k in ("top_fact","finish_fact"))
    if "architectural_citation" in datum:
        require(finish["sha256"] == top["sha256"]
                and finish["path"] == [top["path"][0],"设计楼层基准","architectural_reference","raw"]
                and finish["expected"] == datum["architectural_citation"]["expected"],
                "different nominal surface")
        finish = datum["architectural_citation"]
    docs = {}
    for ref in (top, finish):
        pin = one((p for p in review["sources"] if p["sha256"] == ref["sha256"]), "missing floor source")
        docs[pin["sha256"]] = load(AXIS_REVIEWS, pin)
        sourced(ref, docs)
    floor = datum["floor_evidence"]
    index, *fields = top["path"]
    require(fields == ["设计楼层基准","structural_table_cells",2,"raw"]
            and key_of(docs[top["sha256"]][index]["设计楼层基准"]) == key_of(floor)
            and finish["path"] == ["observations","A-section",floor["architectural_reference"]["handle"],"data","1",0],
            "different level source row")
    sources = docs[finish["sha256"]]["inputs"]
    for role, name in (("architectural","A-notes"),("structural","N02"),("floor_table","P05")):
        anchor, ref = datum[role], sources[name]
        require(ref["dwg_sha256"] == anchor["snapshot"] and ref["dxf_sha256"] == anchor["derived"]["sha256"],
                "wrong zero datum source pair")
    # Bind the cited note sections and the table to the same building.
    arch = datum["architectural"]["entities"]
    note = one((e for e in arch.values() if e.get("1") == datum["architectural"]["label"]), "wrong note")
    number = one((e["1"] for e in arch.values() if e.get("2") == "NO" and e["330"] == note["330"]),
                 "missing note number")
    section = datum["structural"]["label"].split()[0]
    table = datum["floor_table"]
    definition = table["entities"][table["instance"]]["2"]
    ref = (building_number(scope["building"]) + f"# A-notes §{number} / N02 §{section} / "
           + scope["structure"]["drawing_id"] + " " + definition)
    require(datum["building_source"] == ref, "different building or datum citation")


def verify_floor(datum, view=None, inputs=None):
    floor = datum["floor_evidence"]
    require(type(floor["floor"]) is int and str(floor["floor"]) == datum["structure_scope"]["floor"]
            and str(floor["floor"]+1) == datum["structure_scope"]["slab_level"]
            and floor["architectural_level_label"]["raw"] == str(floor["floor"])+"F", "wrong design floor")
    finish = floor["architectural_reference"]
    table = datum["floor_table"]["entities"]
    cells = floor["structural_table_cells"]
    check_level_sources(datum, view, inputs)
    definition = table[datum["floor_table"]["instance"]]["2"]
    require(len(cells) == len({c["handle"] for c in cells}) == 3
            and all(c["owner_definition"] == definition and c["entity"] == table[c["handle"]]["0"] == "TEXT"
                    # Decimal DXF and binary export differ by <1e-12 drawing units here.
                    and all(abs(D(table[c["handle"]][k])-D(str(v))) <= D("1e-9")
                            for k,v in zip(("10","20"),c["xy_in_owner"],strict=True))
                    for c in cells)
            and cells[1]["xy_in_owner"][1] < cells[0]["xy_in_owner"][1] < cells[2]["xy_in_owner"][1]
            and all(table[c["handle"]]["1"] == c["raw"] and table[c["handle"]]["330"]
                == datum["floor_table"]["owner"] for c in cells)
            and cells[0]["raw"] == str(floor["floor"]) and len(cells) == 3
            and D(cells[2]["raw"]) - D(cells[1]["raw"]) == D(floor["structural_height_m"])
            and D(finish["raw"]) - D(cells[1]["raw"]) == D(floor["nominal_difference_m"])
            and cells[-1]["raw"] == datum["top_fact"]["evidence"][0]["expected"]
            and datum["top_fact"]["unit"] == datum["finish_fact"]["unit"] == "m"
            and finish["raw"] == datum["finish_fact"]["evidence"][0]["expected"],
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
    variants = {"endpoint","exit","explicit"}
    require(len(variants.intersection(review)) <= 1 and set(review) - variants == {"version","kind","manifest","scope","request","branch","decision","datum",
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
    refs = review["explicit"]["references"] if "explicit" in review else request["study"]
    prior = load(path.parent, refs["view"])
    def fixed(v):
        return {k: x for k,x in v.items() if k not in ("wire_combination","paired_gap","lighting_control")}
    require("lighting_control" not in prior and key_of(fixed(prior)) == key_of(fixed(view))
            and ("paired_gap" in prior) == ("paired_gap" in view)
            and (not prior.get("wire_combination") or view.get("wire_combination")),
            "different inventory or missing combination")
    datum = decode(checked(base, review["datum"]))
    offset = zero_difference(datum)
    options = {}
    if "exit" in review:
        require(re.fullmatch("[0-9a-f]{64}",digest), "invalid exit authority")
        original = authority_bytes(base / (digest+".json"))
        require(hashlib.sha256(original).hexdigest() == digest and key_of(decode(original)) == key_of(review),
                "different exit review")
        case = review["exit"]
        require(set(case) == {"proof","materials","side"} and case["side"] == scope["side"]
                and "architectural_citation" in datum, "invalid exit evidence")
        seal = key_of([inputs["manifest"],route])
        baseline = decode(authority_bytes(base / ("exit-" + seal + ".json")))
        require(baseline == dict(review=digest,manifest=inputs["manifest"],route=route,
                                 approval="ordinary_finish_no_branch_or_transfer"),
                "missing independent wall-side and interval review")
        options["_exit_case"] = case
    elif "explicit" in review:
        require("architectural_citation" in datum, "missing independent finish")
    else:
        require("architectural_citation" not in datum, "unexpected surface source")
    segment = branch.evaluate(path.parent, request, route, offset_mm=offset, **options)
    require(segment["sources"]["manifest"]["sha256"] == inputs["manifest"]
            and segment["native_sha256"] == request["native_sha256"]
            and not any(segment["grants"].values()), "different source or authorization")
    if "explicit" in review:
        from explicit_count import prepare
        destination = row
        row, values = prepare(base,path,request,row,segment,review,digest,datum,offset)
    check_route(row, segment, scope)
    check_instructions(path, request, route, review["dispositions"])
    check_history(base, review["histories"], route, view["scope"], inputs["manifest"])
    study, slab = segment["study"], segment["slab"]
    changed = study["projection"]
    require(offset == datum_offset(datum, slab, study), "foreign projection frame")
    for role in ("architectural","structural","floor_table"):
        anchor = datum[role]
        verify_anchor((base / review["datum"]["path"]).parent, anchor, role, slab["scope"])
    verify_floor(datum, view, inputs)
    if "exit" in review:
        from control_overlap import ordinary
        names, values = ordinary(row,study["references"],scope["side"])
        peer, = (r for r in rows if r["identity"] == segment["allocation"]["short"])
        require(segment["native_rows"] == [key_of(r) for r in (row,peer)]
                and names == segment["selected_inputs"] and segment["allocation"]["native"]
                == row["geometry_competition"]["overlaps"][0], "different replay")
        name, top, finish, height, side = values
    elif "explicit" in review:
        names = {"top":"top","finish":"finish"}
        name, top, finish, height, side = values
    else:
        names = row["vertical_alternatives"][0]["inputs"]
        name, top, finish, height, side = levels(row, row["vertical_sources"], study["references"]["mount"])
    index = 0 if row["vertical_sources"]["end"] == "start" else -1
    start = changed["sections"][index]
    require(name == study["datum"] and side == study["side"] and datum["side"] == side
            and datum["route"] == route and datum["installation"] == scope["switch"]
            and datum["mount"] == study["references"]["mount"]
            and datum["installation_zone"] == start["slabs"]
            and datum["support"] == start["support"]
            and datum["top_fact"] == row["vertical_sources"]["facts"][names["top"]]
            and datum["finish_fact"] == row["vertical_sources"]["facts"][names["finish"]]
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
    if "exit" in review:
        from support_exit import verify
        control["exit"], pairs = verify(base, case["proof"], control, slab, changed, datum, offset,
                                               segment["transforms"])
        control.update(allocation=segment["allocation"], prior_reasons=row["reasons"],
                       projection_issues=control["issues"], issues=[])
        rise = D(0)
    elif "endpoint" in review:
        from support_endpoint import verify
        control["terminal"] = verify(base, review["endpoint"], control, slab, changed, datum, offset)
        control["projection_issues"] = control["issues"]
        control["issues"] = []
        pairs, rise = [], D(0)
    elif control["issues"] or start["support"]:
        row["control"] = control
        row["reasons"].append("方案 A 支承或板顶未决，水平与引下仅供独立研究")
        return
    else:
        pairs, rise = correspond(slab, changed)
    events = ledger(identity, pairs, start["slabs"], drop)
    rise_m = exact(rise, D("0.001"))
    length = total([h,drop_m,rise_m])
    control.update(rise_m=rise_m, events=events,
                   selection=dict(id=SCENARIO, datum=name, purpose="candidate", status="conditional",
                                  conditional_path_m=length))
    if "allocation" in control or "explicit" in review:
        # No transfer of an old plan-only pipe basis into the wire-only scenario.
        row["contract"] = dict(row["contract"],pipe_basis_m=None)
    row.update(control=control, vertical_choice=SCENARIO, classification="complete", path_m=length,
               wire_m=exact(length,row["count"]), reasons=[], inputs_compatible=True,
               wire_hypothesis="方案 A，灯心沿顶板至贴墙点，沿墙一次引下，板顶逐次升降",
               formula="W = (H_wall_center + Σ|ΔZ_top| + Z_top − Z_finish − H_mount) × N")
    if "explicit" in review:
        destination.update(row)


def selection(rows):
    ids = sorted(r["control"]["identity"]["review"] for r in rows
                 if r.get("control") and r["classification"] == "complete")
    require(len(ids) == len(set(ids)), "duplicate selected control")
    return ids[0] if len(ids) == 1 else ids


def apply(view, inputs, rows):
    value = view["lighting_control"]
    multi = isinstance(value, list)
    ids = value if multi else [value]
    require((not multi or len(ids) >= 2)
            and all(isinstance(h,str) and re.fullmatch("[0-9a-f]{64}", h) for h in ids)
            and len(ids) == len(set(ids)), "invalid or duplicate control review")
    pending, used = [], set()
    for digest in sorted(ids):
        try:
            data = authority_bytes(REVIEWS / (digest + ".json"))
            require(hashlib.sha256(data).hexdigest() == digest, "changed control review")
            review = decode(data)
            route = key_of(review["branch"]["route"])
        except (OSError, KeyError, TypeError, ValueError) as exc:
            if not multi:
                raise ValueError("invalid control review") from exc
            pending.append(digest)
            continue
        require(route not in used, "competing control scenarios for one route")
        used.add(route)
        try:
            with localcontext() as ctx:
                ctx.prec = 80
                admit(review, digest, view, inputs, rows)
            if multi and not any(r.get("control") and r["control"].get("selection")
                                 and r["control"]["identity"]["review"] == digest for r in rows):
                pending.append(digest)
        except (OSError, KeyError, TypeError, IndexError, ArithmeticError, AttributeError, ValueError) as exc:
            if not multi:
                if isinstance(exc, ValueError):
                    raise
                raise ValueError("invalid control evidence") from exc
            pending.append(digest)
    return pending
