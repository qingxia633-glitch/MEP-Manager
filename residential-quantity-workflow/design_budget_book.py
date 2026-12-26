"""Printable Markdown calculation book generated from the same values as the JSON view."""
from decimal import Decimal

LABEL = dict(complete="完整条件导线试算", partial="部分试算", competing="存在竞争",
             missing="关键依据不足", use_unresolved="用途或回路未决")


def num(value):
    return "—" if value is None else format(Decimal(value), ".6f")


def ratio(item):
    n, d = item["numerator"], item["denominator"]
    return f"{n}/{d}（{100*n/d:.2f}%）" if d else "分母未定或为空"


def table(headers, rows):
    def line(cells):
        return "| " + " | ".join(str(s).replace("|", "／").replace("\n", " ") for s in cells) + " |"
    return [line(headers), line(["---"]*len(headers)), *(line(r) for r in rows), ""]


def measurement_lines(layer):
    lines = ["", "## 预算计量口径对照", "",
             f"审核摘要 `{layer['review_sha256']}`。共 {layer['route_count']} 条原生线路。"
             "仅供对量，不改变完整预算资格、覆盖率、合同清单或实际敷设路径。", ""]
    def label(g):
        return "、".join(i["handle"] for i in g["routes"])
    fields = ("original_horizontal_m","horizontal_m","vertical_m","original_wire_m","wire_m","millimetre_wire_m")
    lines += table(["母线","根数及依据","原水平 m","参照水平 m","参照竖向 m",
                    "原单线米","参照单线米","毫米记录单线米"],
                   [[label(g), str(g["count"])+(" 直接" if g["count_basis"] == "direct" else " 条件"),
                     *(num(g[k]) for k in fields)] for g in layer["groups"]])
    lines += table(["材料","原单线米","参照单线米","毫米记录单线米"],
                   [[f"{m['model']} {m['section_mm2']} mm²", *(num(m[k]) for k in fields[-3:])]
                    for m in layer["materials"]])
    lines += ["合计用未舍入值。毫米对照只将各组水平量四舍五入至毫米，再加竖向、乘根数。"
              "合同计量精度另核。空白合计表示缺组合依据。", ""]
    for g in layer["groups"]:
        lines += [f"### {label(g)}", ""]
        for a in g["references"]:
            lines.append(f"- {a['device']['handle']}（{a['method']}）从轮廓 {a['contact']} 到参照 {a['reference']} mm。")
        if g["recovery"]:
            lines.append(f"- 恢复 `{g['recovery']['id']}` 已含在整段内，不再追加。")
        if g["vertical"] == "slab_top":
            lines.append(f"- {g['datum']}，上层板顶 {g['slab_top_m']} − 完成面 {g['finish_m']} "
                         f"− 底边安装高度 {g['installation_height_m']} = {g['vertical_m']} m，非实际轴位。")
        lines += [f"- ({g['horizontal_m']} + {g['vertical_m']}) × {g['count']} = {g['wire_m']} 单线米。", ""]
    return lines


def pending(scenario):
    return "、".join("构造待核（见轴位登记）" if reason == "budget_construction_pending" else reason
                    for reason in scenario["unresolved"])


def calculation_book(view):
    s, loc = view["summary"], view["scope"]
    lines = ["# 住宅逐段设计预算计算书", "",
             f"{loc['building']} · {loc['floor']} 层 · {loc['dwelling']} · {loc['identity']['drawing_id']}",
             "", "计量单位为 m、单线米及 mm²。各段仅在列明条件下试算。表内末位取六位小数，合计使用底稿精度。",
             "", "## 审核总表", ""]
    metrics = [["原照明调查范围的完整条件导线段", ratio(s["window_lighting"])],
               ["主体候选的完整条件导线段", ratio(s["body"])], ["正式整户预算覆盖率", "未核定"]]
    if view["historical"]:
        old = view["historical"]
        metrics.append(["旧窗冻结值（独立统计）", f"{ratio(old)}，{num(old['wire_m'])} 单线米"])
    lines += table(["统计口径", "结果"], metrics)
    lines += table(["分类", "唯一母线数"], [(v, s["classes"].get(k, 0)) for k,v in LABEL.items()])
    if "paired_gap" in s:
        gap = s["paired_gap"]
        lines += table(["线型", "mm²", "原段直接根数", "原段条件根数", "避让恢复一次", "相容时单线米"],
                       [[r["model"], r["section_mm2"], num(r["direct_m"]), num(r["assumed_m"]),
                         num(r.get("recovery_m")), num(r["combined_m"])] for r in s["wire_materials"]])
        pair = [e["route"]["handle"] + " / " + e["end"] for e in gap["ends"]]
        evidence = "条件解释" if gap["material"]["basis"] == "conditional" else "两侧直接标注"
        lines += ["## 同顶板单跨避让", "",
                  f"**{' 至 '.join(pair)}** 跨 {gap['crossed']['handle']}。两端保持开放，"
                  "按灯间绘图避让、同轴同行、无附加高差试算。若需绕行或存在支接，整组撤回。",
                  "", f"两原段小计 {num(gap['native_wire_m'])} 单线米。"
                  f"恢复 {gap['length_m']} m × {gap['material']['count']} 根（{evidence}）"
                  f"＝ {num(gap['wire_m'])} 单线米。成组 **{num(gap['group_wire_m'])} 单线米**。",
                  "", "恢复分量不增加母线数，不建立电气连接，不另列配管、清单或采购量。",
                  "", f"恢复标识 `{gap['id']}`，设计审核记录 SHA-256 `{gap['review_sha256']}`。", ""]
        if gap["combination"] == "unresolved":
            lines += ["组合证据不足，仅列分段与本组试算，跨组总量留空。", ""]
    else:
        lines += table(["线型", "mm²", "直接标注根数的小计", "条件推导根数的小计", "共用工况成立时合计"],
                       [[r["model"], r["section_mm2"], num(r["direct_m"]), num(r["assumed_m"]),
                         num(r["combined_m"])] for r in s["wire_materials"]])
    if "wire_combination" in s:
        joint = s["wire_combination"]
        lines += [f"导线合计采用 {len(joint['members'])} 条独立引下的局部条件，"
                  f"组合证据 SHA-256 为 {joint['evidence']['sha256']}。配管方案另审。", ""]
    if "length_proxies" in s:
        stats = s["length_proxies"]
        lines += ["## B 类 · 设计预算计长代理（独立列示）", "",
                  f"{stats['routes']} 条母线，{stats['alternatives']} 个互斥或独立方案。"
                  "不合计，不计入完整条件导线、覆盖率、清单、签发或采购。"
                  "图示平长加一次引下，未含未知绕行或额外竖向分量。", ""]
        for r in view["rows"]:
            for a in r["vertical_alternatives"]:
                if "proxy_wire_m" not in a:
                    continue
                review = a["axis_review"]
                lines += [f"### {r['identity']['handle']} · {a['id']}", "",
                          f"{review['span']}，{review['side']}。标高基准 {a['datum']}，"
                          f"完成面 {a['local_finish_m']} m，面板底边代理 {a['entry_m']} m。",
                          f"净引下 {a['axis_m']} − {a['entry_m']} = {a['distance_m']} m。"]
                if a["proxy_wire_m"] is not None:
                    label = "未标条件" if "switch_count" in r else "直标"
                    lines += [f"{label} {r['count']} 根同行，{r['model']} {r['section_mm2']} mm²。"
                              f"{r['count']} × ({r['horizontal_m']} + {a['distance_m']})"
                              f" = {a['proxy_wire_m']} ≈ **{num(a['proxy_wire_m'])} 单线米**。"]
                else:
                    lines += ["导线代理量未定，见本段缺证及竞争项。"]
                lines += ["", "构造限制　" + "、".join(review["limitations"]),
                          "待核　" + "、".join(review["open_items"]), ""]
    reviewed = [r for r in view["rows"] if "switch_count" in r]
    if reviewed:
        lines += ["## 未标开关条件根数", "",
                  "仅作设计解释。全段同行，不裁定实际端子、控制配对或回路。轴位互斥，敏感性不汇总。", ""]
        for r in reviewed:
            audit = r["switch_count"]
            item = audit["record"]
            lines += [f"### {r['identity']['handle']} · {item['switch_type']}（图例 {item['legend_row']}）", "",
                      f"开关 {item['switch']['handle']}，灯具 {item['lamp']['handle']}。"
                      f"未标，假定共相 1 根加 {item['returns']} 根返回线，全程 {r['count']} 根。",
                      "限制　" + "、".join(item["limitations"]),
                      f"登记 {audit['sha256']}，原文 {audit['source']['sha256']}。", ""]
            lines.extend(f"- {k}　{text}" for k,text in audit["clauses"].items())
            lines.append("")
            for a in r["vertical_alternatives"]:
                if a.get("switch_count_sensitivity_m") is not None:
                    lines += [f"- {a['id']}　{r['count']} × ({r['horizontal_m']} + {a['distance_m']})"
                              f" ≈ {num(a['switch_count_sensitivity_m'])} 单线米（仅对照）"]
            lines.append("")
    lines += ["## 逐母线明细", ""]
    details = []
    for r in view["rows"]:
        devices = []
        for ep in r["endpoints"].values():
            devices.append("/".join(d["identity"]["handle"] for d in ep["devices"]) or "开放")
        choice = next((x for x in r["vertical_alternatives"] if x["id"] == r["vertical_choice"]), {})
        drop = choice.get("distance_m", "0" if r["path_m"] is not None else None)
        horizontal, horizontal_wire = r["horizontal_m"], r["horizontal_wire_m"]
        if r.get("control", {}).get("events"):
            c = r["control"]
            horizontal, horizontal_wire, drop = c["horizontal_m"], c["horizontal_wire_m"], c["conditional_drop_m"]
        count = str(r["count"]) if r["count"] is not None else "未定"
        basis = {"direct":"直接标注","conditional":"条件解释"}.get(r["count_basis"], "")
        details.append([r["identity"]["handle"], " → ".join(devices), LABEL[r["classification"]],
                        num(horizontal), num(drop), num(r["path_m"]), count+" "+basis,
                        f"{r['model'] or '？'} / {r['section_mm2'] or '？'}", num(horizontal_wire),
                        num(r["wire_m"]), num(r["contract"]["pipe_basis_m"])])
    lines += table(["段","图形端点","状态","水平","净引下","条件路径","根数","自身型号 / mm²",
                    "水平单线分量","全段单线米","配管图示候选"], details)
    if view["summary"].get("pending_controls"):
        lines.append("方案 A 部分成员缺证，仅保留独立结果，组合总量留空。")
    lines += [("水平分量已包含在全段中。方案 A 仅使用换端水平、板顶逐次高差及一次引下，其他段沿用原口径。"
               if any("control" in r for r in view["rows"]) else
               "水平分量已包含在全段中。全段单线米＝（原生水平＋条件净引下）×全程同行根数。") +
              "未决短段、断口和旁系保留独立身份。", "", "## 导管替代方案", ""]
    names = dict(native="自身字段", system="系统行", ordinary_clause="普通照明条款（优先送审）")
    for opt in s["exclusive_conduit_schemes"]:
        parts = "、".join(r["code"]+r["size"]+" "+num(r["path_m"])+" m" for r in opt["known_components"])
        lines += [f"- {names[opt['scheme']]}：{parts or '缺少同敷设方法的全段几何'}；"
                  f"尚缺全段方案 {len(opt['unresolved_routes'])} 条。"]
    lines += ["", "仅列完整导线段对应的管路方案，各方案分别审核。地坪 FC 无独立地坪路线时留空。"
              "系统行须补本段的字段适用证据。", "", "## 板跨、路径与敏感性", ""]
    for r in view["rows"]:
        if not r["vertical_alternatives"] and "explicit_count" not in r:
            continue
        lines += [f"### {r['identity']['handle']}", "",
                  f"水平原精度 {r['horizontal_m']} m。局部来源 {r['vertical_sources']['sheet']['sha256']}。", ""]
        if "control" in r:
            c = r["control"]
            if "explicit_count" in r:
                count = r["explicit_count"]
                mark, = r["visible_marks"]
                lines.append(f"图面 {mark['marker']}/{mark['attrib']} 全段裁定 {r['count']} 根，"
                             f"保留后台 {count['background']} 根竞争记录。已复核完整户内路径，"
                             f"贴墙点与有限梁边相距 {count['face_gap_mm']} mm，未计跨梁。")
            if "exit" in c:
                proof = c["exit"]
                native, selected = ([x["edge"] for x in proof[k]] for k in ("native","selected"))
                lines.append(f"支承带 {proof['support']}，原生过边 {native}，换端过边 {selected}。"
                             f"结构墙 {proof['wall']['entity']} 佐证模型封口，墙端投影已含在水平长度内。"
                             f"保留与 {c['allocation']['short']['handle']} 的原生重合，仅长线按条件计线，"
                             "短段两项材料与实际共管关系未决。")
            if "terminal" in c:
                proof = c["terminal"]
                lines.append(f"同顶支承带 {proof['support']}，实际仅过边 {proof['face']}。"
                             "端部按同顶等价计长，原生投影未决及施工风险保留。")
            lines += [f"方案 A · 审核 {c['identity']['review']}。原生 FC 保留，CC 与 WC 仅作预算解释。",
                      f"灯心至贴墙 {c['horizontal_m']} m。引下参考 ({c['top_mm']} − {c['finish_mm']} − "
                      f"{c['mount_mm']}) / 1000 = {c['conditional_drop_m']} m。",
                      f"板顶累计高差 {c['rise_m']} m。" if c["events"] else "支承或板顶未决，未列全段。",
                      "施工待核　" + "；".join(c["risks"]), ""]
        lines += table(["工况","用途","总板厚 m","板顶 m","完成面 m","管轴 m","孔口代理 m","净引下 m",
                        "几何相加 m","可列条件全段 m","自身根数敏感性（单线米）","构造未决"],
                       [[a["id"], {"candidate":"候选","sensitivity":"敏感性","proxy":"计长代理"}.get(a["purpose"],a["purpose"]),
                         a["total_slab_m"],a["slab_top_m"],a["local_finish_m"],a["axis_m"],a["entry_m"],
                         num(a["distance_m"]),num(a["geometric_trial_path_m"]),num(a["conditional_path_m"]),
                         num(a["native_count_sensitivity_m"]), pending(a) or "—"]
                        for a in r["vertical_alternatives"]])
        for a in r["vertical_alternatives"]:
            if "axis_review" in a:
                review = a["axis_review"]
                lines.append(f"- {a['id']} · 显式预算轴（非实测），登记 {review['sha256']}。")
                if a["purpose"] == "sensitivity":
                    title = "  仅作敏感性对照。" if "switch_count" in r else "  仅作几何与自身字段敏感性对照。"
                    lines.append(title
                                 + "、".join(review["limitations"] + review["open_items"]))
        if r["wire_m"]:
            lines += [f"条件计算　{r['path_m']} m × {r['count']} = **{r['wire_m']} 单线米**。",
                      f"其中一次引下采用{r['wire_hypothesis']}。", ""]
    lines += ["## 逐段来源、竞争解释及清单口径", ""]
    for r in view["rows"]:
        tags = "、".join(x["marker"]+"/"+x["attrib"] for x in r["visible_marks"]) or "无直接标注"
        opts = "；".join(f"{o['code']}{o['size']}（{names[o['scheme']]}，{num(o['path_m'])} m）"
                        for o in r["conduits"]) or "尚无候选"
        lines += [f"- **{r['identity']['handle']}**　{tags}；{opts}。"
                  + "；".join(r["reasons"] or [r["wire_hypothesis"] or "见逐段明细"])+"。"]
    lines += ["", "### 合同附件清单条款", ""]
    for record in view["contract_sources"]:
        lines.append("- "+"　".join(str(v) for k,v in record["cells"].items() if k[:1] in ("A","B","E")).replace("\n"," "))
    lines += ["", "板墙内综合垂直深度不再计入配管图示基数。箱端预留须另有同箱盘面尺寸及进箱导线；"
              "实际箱端预留待核。盒至灯具连接材料按灯具综合内容处理。正式导线、导管及采购量均未签发。",
              "", "### 计算来源索引", "", f"- 图纸快照：{loc['identity']['snapshot']}",
              f"- 工作流清单：{view['inputs']['manifest']}；规则库：{view['inputs']['rule_version']}。"]
    for reg in view["regions"]:
        lines.append(f"- 调查空间 {reg['id']}，版本 {reg['version']}，依据 {reg['basis']}。")
    if "measurement" in view:
        lines += measurement_lines(view["measurement"])
    return "\n".join(lines)+"\n"
