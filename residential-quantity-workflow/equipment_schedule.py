"""One locator view per household. Other symbols are search references only."""
from collections import Counter
from copy import deepcopy

from dwelling_book import index_view, _context
from decimal import Decimal
from residential_identity import description, floor_id
from socket_budget import residence, fields, text, digest, key_of, require


def inventory(request,pin):
    q = deepcopy(request)
    fields(q,"views location layout dwelling cards")
    require(pin==key_of(q) and type(q["views"]) is list and q["views"] and type(q["cards"]) is list
            and text(q["dwelling"]),
            "unbound placement")
    scope = q["views"][0]["scope"]
    books, devices, instances = {}, {}, set()
    missing, orphan, unclear = [], [], []
    for v in q["views"]:
        s = v["scope"]
        sheet = s["sheet"]
        require(sheet not in books and all(s[k]==scope[k] for k in ("project","building","floor","revision")),
                "incompatible frame set")
        require(s.get("dwelling",q["dwelling"])==q["dwelling"] and s["layout"] in ("joint",q["layout"]),
                "foreign household")
        b = books[sheet] = index_view(v,key_of(v))
        entities = v["devices"]+v["wires"]
        owner = entities[0].get("owner") if entities else None
        require(owner not in {x["h"] for x in entities}, "owner is entity")
        for obj in entities:
            p = obj["p"] if "p" in obj else obj["v"][0]
            _context(obj,s,owner,Decimal(str(p[2])))
            if obj["area"] in (q["layout"],"boundary"):
                require(all(obj.get(k,q["dwelling"])==q["dwelling"] for k in ("dwelling","scope")), "wrong dwelling")
            else:
                require(all(obj.get(k)!=q["dwelling"] for k in ("dwelling","scope")),
                        "classification hides a household observation")
            h = obj["h"]
            k = (s["snapshot"],tuple(s["parent"]),h)
            require(k not in instances,"replayed object")
            instances.add(k)
        for d in v["devices"]:
            devices[sheet,d["h"]] = d
            if not b["by_device"][d["h"]]:
                orphan.append([sheet,d["h"]])
        for h,ends in b["contacts"].items():
            for i,ds in enumerate(ends):
                if len(ds)!=1:
                    missing.append([sheet,h,i,list(ds)])
            if len(b["labels"][h])!=1:
                unclear.append([sheet,h])
    sheet = q["location"]
    require(sheet in books,"missing locator")
    locator = books[sheet]["observation"]["scope"]
    if locator["layout"] == "joint":
        # A shared sheet can locate records for two plans, never settle a dwelling.
        areas = {d["area"] for (k,h),d in devices.items() if k == sheet and floor_id(d["area"])}
        require("residence" not in locator and q["layout"] in areas and len(areas) > 1
                and floor_id(locator["floor"]) and q["dwelling"] == locator["floor"]+"F-"+q["layout"], "unbound plan on shared sheet")
        locator = dict(locator,layout=q["layout"])
    require(residence(locator, q["layout"], q["dwelling"], locator=True),
            "no independent residential locator")
    targets = {h:d for (k,h),d in devices.items() if k==sheet and d["area"] in (q["layout"],"boundary")}
    inside, boundary = Counter(), Counter()
    cards, boxes, repeats = {}, [], {}
    for item in q["cards"]:
        fields(item,"id native category model height installation room system circuit part legend contract aliases")
        h = item["id"]
        require(h in targets and h not in cards and key_of(targets[h])==item["native"]
                and description(item["category"]) and digest(item["legend"]) and type(item["aliases"]) is list
                and all(item[k] is None or description(item[k]) for k in
                        ("model","height","installation","room","system","circuit","part","contract")),
                "missing symbol review")
        d = targets[h]
        references = set()
        for a in item["aliases"]:
            fields(a,"view h")
            x = a["view"],a["h"]
            require(x in devices and x not in references and x[0]!=sheet and devices[x]["area"]==d["area"],
                    "foreign candidate")
            references.add(x)
            repeats.setdefault(x,[]).append(h)
        cards[h] = dict(evidence=item,area=d["area"],quantity=None,installed=None)
        if item["part"]:
            boxes.append(dict(device=h,kind=item["part"],quantity=None,included=None))
        (boundary if d["area"]=="boundary" else inside)[item["category"]]+=1
    require(cards.keys()==targets.keys(),"incomplete locator register")
    return dict(pin=pin,views=list(books.values()),cards=cards,boxes=boxes,
                competing_aliases=[[s,h,v] for (s,h),v in repeats.items() if len(v)>1],
                inside=dict(inside),boundary=dict(boundary),unbound_ends=missing,
                no_direct_contact=orphan,no_unique_label=unclear,
                actual_axis=None,formal=None,procurement=None)


def replay(request,pin,expected):
    result=inventory(request,pin)
    require(key_of(result)==key_of(expected),"changed spatial record")
    return result
