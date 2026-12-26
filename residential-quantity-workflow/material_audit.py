"""Read-only reconciliation of an independently pinned design view. No approval API."""
from decimal import Decimal as D, localcontext
from dwelling_inventory import require
from route_intervals import key_of
from slab_sources import handle


def group(items):
    """Internal movement journal. A single interval per owner and material run."""
    seen, axes, totals = set(), set(), {}
    units = {"wire":"single_m","pipe":"pipe_m","cable":"cable_m","device":"each"}
    with localcontext() as ctx:
        ctx.prec = 160
        for r in items:
            require(set(r)==set("owner kind id use stock model size m n".split()) and
                    all(isinstance(r[k],str) and r[k].strip()==r[k] and r[k]
                        for k in ("owner","kind","id","stock","use","model","size"))
                    and r["kind"] in ("horizontal","drop","box","gap","step","reserve","device")
                    and r["stock"] in units and type(r["n"]) is int and r["n"]>0
                    and (r["stock"]=="wire" or r["n"]==1)
                    and (r["kind"]=="device")== (r["stock"]=="device")
                    and (r["kind"]!="reserve" or r["n"]==1 and r["stock"]=="wire"),
                    "invalid event or units")
            try:
                m = D(r["m"])
            except (ArithmeticError,TypeError) as exc:
                raise ValueError("unknown amount") from exc
            require(type(r["m"]) is str and m.is_finite() and 0<=m and
                    (r["stock"]!="device" or m==1), "non-physical amount")
            identity = r["stock"],r["kind"],r["id"]
            require(identity not in seen,"reused event")
            seen.add(identity)
            if r["kind"]=="horizontal":
                axis = r["stock"],handle(r["owner"])
                require(axis not in axes,"two paths for one run")
                axes.add(axis)
            group_id = r["stock"],r["model"],r["size"],r["use"]
            totals[group_id] = totals.get(group_id,D(0))+m*r["n"]
    return [dict(stock=s,model=m,size=z,use=u,unit=units[s],amount=str(totals[s,m,z,u]))
            for s,m,z,u in sorted(totals)]


def rebuild(view, approved):
    """A report needs a separate pin. No writes or authorization, even on exact agreement."""
    from delivery_ledger import digest
    require(key_of(view)==approved and view["kind"]=="unissued_residential_design_budget"
            and type(view["version"]) is int and view["version"]==1,"different calculation")
    with localcontext() as ctx:
        ctx.prec = 160
        s = view["summary"]
        rows = {handle(r["identity"]["handle"]):r for r in view["rows"]}
        require(rows and len(rows)==len(view["rows"]) and all(view[k] is None for k in (
            "formal_wire","formal_conduit","real_box_reserve","procurement","whole_dwelling_coverage")),
            "material scope")
        complete = {h:r for h,r in rows.items() if r["classification"]=="complete"}
        require(all(all(r["identity"][k]==v for k,v in view["scope"]["identity"].items())
                    for r in rows.values()), "different drawing")
        from collections import Counter
        require(Counter(r["classification"] for r in rows.values())==s["classes"]
                and all(r["wire_m"] is None for h,r in rows.items() if h not in complete)
                and s["body"]==dict(numerator=len(complete),denominator=len(rows)), "different full roster")
        mat, = s["wire_materials"]
        for basis,field in (("direct","direct_m"),("conditional","assumed_m")):
            subset = [D(r["wire_m"]) for r in complete.values() if r["count_basis"]==basis]
            require((sum(subset) if subset else None)==(D(mat[field]) if mat[field] is not None else None),
                    "incompatible evidence subtotals")
        require(sorted(map(key_of,mat["routes"]))==sorted(key_of(r["identity"]) for r in complete.values()),
                "wrong material roster")
        require(s["wire_combination"]["scope"]=="conditional_wire_only", "wrong combination purpose")
        drops = s["wire_combination"]["members"]
        ends = {handle(d["route"]["handle"]):d for d in drops}
        require(len({v["datum"] for v in drops})<=1 and len(ends)==len(drops) and ends.keys()=={h for h,r in complete.items()
                if r["category"]=="switch_drop"}, "wrong vertical roster")
        events, supports, amounts = [],set(),{}

        def debit(h, r, kind, eid, value, n=None):
            require((r["model"],r["section_mm2"])==(mat["model"],mat["section_mm2"]),
                    "different material")
            events.append(dict(owner=h,id=eid,kind=kind,use="lighting",stock="wire",model=r["model"],
                               size=r["section_mm2"],m=str(value),n=r["count"] if n is None else n))

        for h,r in sorted(complete.items()):
            require(r["inputs_compatible"] is True and r["full_body"] is True
                    and all(r[k] is None for k in ("formal_wire","formal_conduit","procurement"))
                    and type(r["count"]) is int and r["count"]>0
                    and (r["count_basis"]=="conditional" and not r["visible_marks"]
                         or r["count_basis"]=="direct" and r["visible_marks"]
                         and r["count"]==r["count_evidence"]["preferred"]
                         and all(y["value"]==r["count"] and y["interval"]==[0,1] for y in r["visible_marks"]))
                    and ("explicit_count" not in r or r["explicit_count"]["interval"]==[0,1]),
                    "incomplete or conflicting material basis")
            c = r.get("control")
            x = D(c["horizontal_m"] if c else r["horizontal_m"])
            debit(h,r,"horizontal",h,x)
            if h in ends:
                d = ends[h]
                dev, = r["endpoints"][d["end"]]["devices"]
                require(dev["kind"]=="light_switch" and d["device"]==dev["identity"] and d["route"]==r["identity"] and
                        d["scenario"]==r["vertical_choice"],"misbound drop")
                if c:
                    journal = c["events"]
                    require(c["selection"]["status"]=="conditional" and journal["identity"]==c["identity"],
                            "unbound control")
                    items = journal["by_kind"]
                    one, = items["switch_drop"]
                    require(set(items)==set("switch_drop lamp_drop slab explicit_vertical included_3d gap wall_extra other_vertical".split())
                            and c["inventory"]==dict.fromkeys(items,"not_included")
                            and one["accounting"]=="counted_once" and c["procurement"] is None
                            and digest(c["identity"]["review"]), "stale control inventory")
                    v = D(c["conditional_drop_m"])
                    require(journal["identity"]["switch"]==d["device"] and journal["identity"]["route"]==r["identity"] and
                            one["after"]==d["device"] and D(one["included_mm"])==1000*v==
                            D(c["top_mm"])-D(c["finish_mm"])-D(c["mount_mm"])
                            and all(not rows for k,rows in items.items() if k not in ("slab","switch_drop")),
                            "unreconciled vertical")
                    rise = D(0)
                    for e in items["slab"]:
                        event = e["native"]["event_id"]
                        require(event not in supports and D(e["included_mm"])==abs(D(e["direction"])),
                                "support consumed twice")
                        supports.add(event)
                        amount = D(e["included_mm"])/1000
                        rise += amount
                        if amount:
                            debit(h,r,"step",event,amount)
                    require(rise==D(c["rise_m"]),"different slab amount")
                    x += rise
                else:
                    use, = [z for z in r["vertical_alternatives"] if z["id"]==d["scenario"]]
                    v = D(use["distance_m"])
                    require(v==D(use["axis_m"])-D(use["entry_m"]),"different axis")
                debit(h,r,"drop",handle(d["device"]["handle"]),v)
                x += v
            require(x==D(r["path_m"]) and x*r["count"]==D(r["wire_m"]), "different length")
            amounts[h] = r["wire_m"]
        gap = s.get("paired_gap")
        require(bool(gap)==any(r["category"]=="paired_horizontal" for r in complete.values()),
                "missing paired recovery")
        if gap:
            obs=gap["observation"]
            require(obs["unique"] is True and obs["engineering_approval"] is None
                    and gap["combination"]=="conditional_wire_only"
                    and D(gap["length_m"])==D(obs["length_m"])>0
                    and sum(D(i["length_mm"]) for i in gap["intervals"])==D(gap["length_mm"])
                    and len(gap["lamps"])==2 and all(
                        e["route"]["handle"]==obs[k] and e["end"]==obs[k+"_side"]
                        and complete[handle(obs[k])]["count_basis"]==gap["material"]["basis"]
                        for k,e in zip(("a","b"),gap["ends"])), "unbound recovery")
            require(D(gap["length_mm"])==1000*D(gap["length_m"]) and digest(gap["review_sha256"])
                    and all(gap[k] is None for k in ("procurement","contract_quantity","electrical_connection")),
                    "gap amount or authority")
            lineage = dict(scenario=gap["scenario"],crossed=gap["crossed"],
                           endpoints=[dict(route=v["route"],end=v["end"]) for v in gap["ends"]])
            require(key_of(lineage)==gap["id"] and gap["material"]["model"]==mat["model"]
                    and gap["material"]["section_mm2"]==mat["section_mm2"]
                    and gap["observation"]["crossed"]==[gap["crossed"]["handle"]]
                    and rows[handle(gap["crossed"]["handle"])]["identity"]==gap["crossed"], "gap identity")
            hs = [handle(a["route"]["handle"]) for a in gap["ends"]]
            require(len(hs)==len(set(hs))==2 and set(hs)=={h for h,r in complete.items()
                    if r["category"]=="paired_horizontal"} and all(
                    a["route"]==complete[h]["identity"] and gap["material"]["count"]==complete[h]["count"]
                    and not complete[h]["endpoints"][a["end"]]["devices"]
                    and a["wcs"]==complete[h]["endpoints"][a["end"]]["wcs"] for a,h in zip(gap["ends"],hs))
                    and D(gap["length_m"])*gap["material"]["count"]==D(gap["wire_m"])==D(mat["recovery_m"]),
                    "wrong gap")
            debit("+".join(sorted(hs)),complete[hs[0]],"gap",gap["id"],gap["length_m"])
        base, = group(events)
        require(D(base["amount"])==D(mat["combined_m"]), "old subtotal")
        p = view.get("panel_outgoing")
        if p:
            require(all(p.get(k) is None for k in ("installed_terminal","formal_wire","formal_conduit",
                                                  "real_box_reserve","procurement","actual_port"))
                    and (p["status"]=="complete" and p.get("review_kind")=="panel_design_v2"
                         or p["status"]=="partial" and p["combined_m"] is None),
                    "unsupported or inconsistent panel report")
        if p and p["status"]=="complete":
            require(p["pipe_m"] is None and not p["events"]
                    and all(view["panel_condition"][k] is None for k in
                            ("conditional_single_wire_m","formal_single_wire_m","procurement")),
                    "unreconciled panel events")
            sub = p["subject"]
            h = handle(sub["route"]["handle"])
            r = rows[h]
            panel, = r["endpoints"][sub["end"]]["devices"]
            lamp, = r["endpoints"][{"end":"start","start":"end"}[sub["end"]]]["devices"]
            require(p["decision"]["interval"]==[0,1] and p["decision"]["conductors"]==["L","N","PE"]
                    and p["decision"]["material"]==[r["model"],r["section_mm2"]],
                    "panel wiring basis")
            require(panel["identity"]==sub["panel"] and panel["kind"]=="panel"
                    and lamp["identity"]==sub["lamp"] and lamp["kind"]=="ordinary_lamp"
                    and r["classification"]=="partial" and r["horizontal_m"]==p["horizontal_m"]
                    and D(p["path_wire_m"])==D(p["path_m"])*r["count"], "panel endpoint")
            with localcontext() as panel_precision:
                panel_precision.prec = 100
                expected = D(p["horizontal_design_m"])+D(p["rise_m"])+D(p["vertical_m"])
            require(h not in complete and r["category"]=="panel_endpoint" and sub["route"]==r["identity"]
                    and sub["scope"]==view["scope"] and not p["missing"] and p["horizontal_mode"]=="replace_native"
                    and D(p["path_m"])==expected
                    and p["member_count"]==len(complete)+1,"foreign or partial panel")
            debit(h,r,"horizontal",h,p["horizontal_design_m"])
            debit(h,r,"box",handle(sub["panel"]["handle"]),p["vertical_m"])
            require(not D(p["rise_m"]),"additional support needs event ownership")
            allowance = p["allowance_events"]
            require(sorted(a["wire"] for a in allowance)==["L","N","PE"] and r["count"]==len(allowance),
                    "core missing")
            for a in allowance:
                require(a["id"]==key_of([sub["panel"],sub["route"],sub["end"],a["wire"]])
                        and all(a[k]==sub[k] for k in ("panel","route","end","circuit"))
                        and (a["model"],a["section"])==(r["model"],r["section_mm2"])
                        and D(a["counted_m"])==D(a["new_m"])==D(p["width_m"])+D(p["height_m"])
                        and a["prior_m"] is None and digest(a["source"]) and a["source"]==p["decision"]["source"], "reserve identity")
                debit(h,r,"reserve",a["id"],a["new_m"],1)
            require(sum(D(a["new_m"]) for a in allowance)==D(p["allowance_m"])
                    and D(p["member_wire_m"])==D(p["path_m"])*r["count"]+D(p["allowance_m"])
                    and D(p["combined_m"])==D(base["amount"])+D(p["member_wire_m"]), "panel subtotal")
            amounts[h] = p["member_wire_m"]
        journal, = group(events)
        reconciled = D(base["amount"])+(D(amounts[h]) if len(amounts)>len(complete) else 0)
        delta = reconciled-D(journal["amount"])
        return dict(members=amounts,events=events,material=[dict(journal,amount=str(reconciled))],
                    component_precision_delta=str(delta),supports=sorted(supports),
                    pending=sorted(set(rows)-amounts.keys()),formal=None)
