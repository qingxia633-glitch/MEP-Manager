"""Pinned same-dwelling power observations. No service assignment by proximity."""
from copy import deepcopy
import re
from decimal import Decimal, Context, localcontext

from delivery_ledger import digest
from residential_identity import description, event_ref, private_name, residence, text
from dwelling_book import index_view, socket_trial, key_of
from dwelling_inventory import require
from slab_sources import handle


def fields(row, expected):
    require(type(row) is dict and set(row) == set(expected.split()), "unexpected record")


def ordinary_service(q, pin, row):
    s = q["scope"]
    require(residence(s, s["layout"], s.get("dwelling")) and private_name(s["panel"])
            and row["label"] == "WL2" and row["purpose"] == "普通插座+弱电箱电源"
            and row["laying"] == "FC/WC" and row["pipe"] == "RPE25" and row["model"] == "BV"
            and row["size"] == "4" and row["n"] == 3 and text(row["sheet"])
            and all(handle(row[k]) == row[k] for k in ("panel_h","frame","h")), "different service")
    require(set(row)<=set("label h layout panel frame sheet breaker use purpose traces source panel_h "
                           "n model size pipe laying".split()), "unreviewed system extension")
    allowed = {row["label"],row["purpose"],"FC","BV-3x4-RPE25-WC","L.N.PE"}
    if row.get("breaker"):
        require(re.fullmatch(r"RCB[0O]-[0-9]+/1P\+N C[0-9]+/[0-9]+mA",row["breaker"])
                and row["breaker"] in row["traces"],"unreviewed protection entry")
        allowed.add(row["breaker"])
    require(set(row["traces"])<=allowed,"additional system statements")
    cells = [row["frame"],row["panel_h"]]
    require(allowed-{"L.N.PE"}<=set(row["traces"]), "missing system entry")
    for label in row["traces"]:
        path = row["traces"].get(label)
        require(type(path) is list and path and all(handle(h)==h for h in path)
                and len(path)==len(set(path)), "missing system cell")
        cells.append(path[-1])
    require(row["traces"][row["label"]][-1] == row["h"] and len(cells)==len(set(cells)),
            "ambiguous system cell")
    book = index_view(q,pin)
    devices = {d["h"]:d for d in q["devices"]}

    def competes(w,arrow):
        hits=[x for x in q["hits"] if x["edge"]==w["h"]]
        linked=[w,arrow,*hits,*(devices[x["device"]] for x in hits)]
        return (w["area"]==s["layout"] or any(x["device"]==s["panel_ref"] for x in hits)
                or any(x.get("dwelling")==s["dwelling"] or x.get("scope")==s["dwelling"]
                       or "panel_ref" in x and handle(x["panel_ref"])==s["panel_ref"] for x in linked))

    def same_panel(x):
        return (x["panel"]==s["panel"] or x.get("dwelling")==s["dwelling"] or
                x.get("scope")==s["dwelling"] or
                "panel_ref" in x and handle(x["panel_ref"])==s["panel_ref"] or
                x.get("source")==row["source"]
                and handle(x.get("frame"))==row["frame"] and handle(x.get("panel_h"))==row["panel_h"])

    require(sum(1 for x in q["rows"] if x["label"]=="WL2" and same_panel(x))==1
            and sum(1 for a in q["arrows"] if a["label"]=="WL2"
                    and any(w["h"] in book["targets"][a["h"]] and competes(w,a)
                            for w in q["wires"]))==1, "ambiguous feed")
    return book, devices


def subject(q, pin, chain):
    """Recreate the source tuple independently of the proposed policy."""
    trial = socket_trial(q, pin, chain)
    book, devices = ordinary_service(q,pin,trial["row"])
    s = q["scope"]
    row = trial["row"]
    paths = []
    for leg in trial["legs"]:
        h = leg["route"]
        ends = book["contacts"][h][::-1 if leg["reverse"] else 1]
        ids = [next(iter(ds),None) for ds in ends]
        require(handle(leg["native"]["owner"]) == leg["native"]["owner"]
                and all(devices[k]["owner"]==leg["native"]["owner"] for k in ids if k),
                "unscoped model owner")
        for k in [leg["native"],*(devices[d] for d in ids if d)]:
            require(k.get("installation_z") is None and k.get("power","220V") in ("220V","230V")
                    and k.get("stock",["BV","4","3","RPE25"])==["BV","4","3","RPE25"],
                    "unreviewed component conflict")
            require(all(k.get(n,"WL2")=="WL2" for n in ("circuit","service")), "conflicting route")
        paths.append(dict(h=h, ends=ids, reverse=leg["reverse"], interval=["0","1"],
                          native=key_of(leg["native"]), symbols=key_of(ends)))
    return dict(view=pin,scope=s,row=row,paths=paths,arrow=book["labels"][chain[0]][0])


def feed(observation, pin, chain, review, seal):
    """Return an interval ledger of candidates, never prices or installed quantities."""
    q,r = deepcopy((observation,review))
    require(key_of(r)==seal, "unreviewed power interpretation")
    fields(r,"target version source quote status options exceptions local prior spans")
    subject_now = subject(q,pin,chain)
    require(key_of(subject_now)==key_of(r["target"]) and type(r["version"]) is int and r["version"]==1
            and r["options"]==["1A","2A","3A+D","4A+C"] and r["status"]=="reviewed"
            and digest(r["source"]) and type(r["quote"]) is str and description(" ".join(r["quote"].splitlines())) and r["prior"]==[] and r["exceptions"]==[],
            "revoked, occupied or foreign service")
    require(type(r["spans"]) is list and len(r["spans"])==len(chain) and type(r["local"]) is list,
            "incomplete segment manifest")
    changes = {}
    for edit in r["local"]:
        fields(edit,"h interval method pipe service source model size n target change")
        h = edit["h"]
        require(h in chain and h not in changes and edit["target"]==key_of(subject_now)
                and edit["interval"]==["0","1"] and edit["service"]=="WL2"
                and edit["method"]=="FC" and edit["pipe"] in ("PC25","RPE25","SC25")
                and edit["model"]=="BV" and edit["size"]=="4" and type(edit["n"]) is int and edit["n"]==3
                and digest(edit["source"]) and edit["change"] in ("local","revision"),
                "conflicting or partial local instruction")
        changes[h] = edit
    book = index_view(q,pin)
    trial = socket_trial(q,pin,chain)
    ports, sections, pipes, bundles = {}, [], set(), set()
    with localcontext(Context(prec=220)):
        for seg, link, leg in zip(r["spans"],subject_now["paths"],trial["legs"],strict=True):
            fields(seg,"h interval service method source pipe bundle clear")
            h = seg["h"]
            require(h==link["h"] and seg["interval"]==link["interval"] and seg["service"]=="WL2"
                    and seg["method"] in ("FC","pending") and type(seg["clear"]) is bool
                    and digest(seg["source"]) and all(event_ref(seg[k]) for k in ("pipe","bundle"))
                    and seg["pipe"] not in pipes and seg["bundle"] not in bundles,
                    "wrong scope or ambiguous pipe/bundle")
            pipes.add(seg["pipe"])
            bundles.add(seg["bundle"])
            for i,device in enumerate(link["ends"]):
                if device:
                    ports.setdefault(device,[]).append([h,"in" if i else "out"])
            clause = changes.get(h)
            clear = seg["clear"]
            sections.append(dict(**link,pipe_id=seg["pipe"],bundle=seg["bundle"],
                pipe=(clause["pipe"] if clause else trial["row"]["pipe"]) if clear else None,
                wire=["BV","4",3] if clear else None,method=seg["method"],
                projected_m=leg["m"],candidate_wire_m=str(Decimal(leg["m"])*3) if clear else None,
                background=leg["native"]["xd"],clause=clause,source=seg["source"]))
    outside = {d:[pair for pair in book["by_device"][d] if pair[0] not in chain] for d in ports}
    return dict(subject=subject_now,review=seal,projection=trial,ports=ports,other_ends=outside,
                sections=sections,formal=None,actual_circuit=None,procurement=None,
                installed_axis=None,actual_box=None,budget=None)
