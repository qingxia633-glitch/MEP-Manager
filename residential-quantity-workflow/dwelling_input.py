"""Source-only input boundary for the single dwelling adapter."""
import hashlib
import json
import re
from io import BytesIO
from decimal import Decimal as D
from pathlib import Path

from socket_budget import key_of, fields, require, digest


def digest_file(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def load(path):
    def unique(pairs):
        obj = dict(pairs)
        require(len(obj) == len(pairs), "duplicate input key")
        return obj

    def invalid(value):
        raise ValueError("non-finite input")

    return json.loads(Path(path).read_bytes(), object_pairs_hook=unique, parse_constant=invalid)


def catalog(root, sources):
    files = {}
    for role, item in sources.items():
        fields(item, "file sha256")
        name = item["file"]
        require(re.fullmatch(r"[\w-]+\.(?:dxf|json)", name, flags=re.I), "invalid source name")
        p = root / name
        require(p.is_file() and not p.is_symlink() and p.resolve().parent == root.resolve()
                and digest_file(p) == item["sha256"], "missing or changed source: "+name)
        files[role] = p
    require(len(files) == len(set(files.values())) and set(root.iterdir()) == set(files.values()),
            "unexpected input or aliased source")
    return files


def _cells(path, spec):
    """Read only configured native table cells, not cached elevation numbers."""
    fields(spec, "owner cells")
    wanted = spec["cells"]
    require(len(set(wanted)) == len(wanted) and
            all(re.fullmatch("[1-9A-F][0-9A-F]*", h) for h in [*wanted, spec["owner"]]),
            "noncanonical table reference")
    # Keep DXF group alignment: a coordinate value '0' is not a record separator.
    found = {}
    record = {}

    def take():
        handles = record.get(b"5", [])
        for raw in handles:
            h = raw.upper().lstrip(b"0").decode("ascii")
            if h not in wanted:
                continue
            require(h not in found and len(handles) == 1 and record[b"0"] == [b"TEXT"]
                    and record[b"330"] == [spec["owner"].encode()]
                    and record.get(b"60", [b"0"]) == [b"0"]
                    and record.get(b"410",[b"Model"]) == [b"Model"]
                    and record.get(b"67", [b"0"]) == [b"0"], "ambiguous table source")
            def one(k):
                x, = record[k]
                return x.decode("ascii")
            found[h] = dict(h=h, owner=spec["owner"], x=one(b"10"), y=one(b"20"), text=one(b"1"))

    with BytesIO(path.read_bytes()) as f:
        for code, value in zip(f, f, strict=True):
            code = code.strip()
            if code == b"0":
                take()
                record = {}
            if code in (b"0", b"5", b"330", b"1", b"10", b"20", b"60", b"67", b"410"):
                record.setdefault(code, []).append(value.strip())
    take()
    require(set(found) == set(wanted), "missing table cell")
    return [found[h] for h in wanted]


def floors(files, refs, floor):
    fields(refs, "section structure check")
    data = {name: _cells(files[name], item) for name, item in refs.items()}
    for name, (label, level, *rest) in data.items():
        require(label["text"] == floor + ("F" if name == "section" else "")
                and abs(D(label["y"])-D(level["y"])) < 500
                and abs(D(label["x"])-D(level["x"])) < 2000
                and all(re.fullmatch(r"-?\d+(\.\d+)?", v["text"]) for v in [level,*rest]),
                "different floor or annotation row")
    (_, finish, height), (_, slab), (_, proof, upper) = (data[k] for k in ("section","structure","check"))
    label = data["section"][0]
    require(abs(D(height["y"])-D(label["y"])) < 500 and abs(D(height["x"])-D(label["x"])) < 3000,
            "wrong storey height row")
    require(D(proof["text"]) == D(slab["text"]) and D(slab["text"]) <= D(finish["text"]) < D(upper["text"])
            and (D(upper["text"])-D(slab["text"]))*1000 == D(height["text"])
            and 0 < D(upper["y"])-D(proof["y"]) < 1000
            and abs(D(upper["x"])-D(proof["x"])) < 500, "level sources disagree")
    return dict(floor=floor, finish_m=finish["text"], slab_m=slab["text"], upper_m=upper["text"],
                cells=data, level_source=key_of([data, {k:digest_file(files[k]) for k in data}]))


def pin(selection, project, request):
    return dict(selection=selection, project=key_of(project), request=key_of(request))


def verify_table(structure, check):
    """In this supported schedule the floor label sits between adjoining slab lines."""
    for label,level in (structure,check[:2]):
        require(D(level["x"])>D(label["x"]) and D(level["y"])<D(label["y"]),
                "slab belongs to another storey")
    require(D(check[2]["x"])>D(check[0]["x"]) and D(check[2]["y"])>D(check[0]["y"]),
            "wrong upper slab")


def settings_check(settings):
    """Settings describe the drawing dialect and project rules, never an answer or a feed list."""
    import math
    fields(settings,"project building revision floor snapshot dxf plans layers legend alias_mm "
                    "standard_floors project_number living_layout room_search_mm neighbour_search_mm pitch_mm")
    fields(settings["layers"],"frame device wire")
    for k in ("alias_mm","room_search_mm","neighbour_search_mm"):
        value = settings[k]
        require(type(value) in (float,int) and math.isfinite(value) and value>0, "invalid search distance")
    require(re.fullmatch(r"[1-9][0-9]*(?:\.[0-9]+)?",settings["pitch_mm"]), "invalid pitch")
    keys = set("category layer part kind text sample child visible rating sample_text".split())
    for item in settings["legend"].values():
        require({"category","layer"}<=item.keys()<=keys and
                all(isinstance(v,str) and v.strip() for v in item.values()),"unsupported legend fields")


def prepare(root, project, selection):
    fields(project, "sources refs settings rules")
    fields(project["sources"], "electric structure section check plan detail")
    files = catalog(root, project["sources"])
    settings = project["settings"]
    settings_check(settings)
    fields(selection, "project building floor revision layout dwelling")
    require(all(selection[k] == settings[k] for k in ("project","building","floor","revision"))
            and selection["layout"] in settings["plans"]
            and selection["dwelling"] == selection["floor"]+"F-"+selection["layout"]
            and project["sources"]["electric"]["sha256"] == settings["dxf"],
            "unknown household or version")
    level = floors(files, project["refs"], selection["floor"])
    verify_table(level["cells"]["structure"],level["cells"]["check"])
    rules = project["rules"]
    fields(rules, "dd pitch bedside living contract")
    require(len(set(rules.values())) == len(rules) and all(digest(v) for v in rules.values()), "unbound project rules")
    walls = [load(files[k]) for k in ("plan","detail")]
    require(walls[0]["sha"] != walls[1]["sha"] and all(not w["errs"] for w in walls),
            "wall sources incomplete or repeated")
    config = dict(settings, **selection)
    config["quantity"] = dict(level, walls=walls, decision=key_of([rules,selection,project["sources"]]),
                              dd_rule="1A", contract="attachment2/QD.007")
    return files["electric"], config
