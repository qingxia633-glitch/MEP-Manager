# 独立交付范围与材料条件清册

公开入口在当前目录执行，输出指定未占用的新文件。独立审核给出来源及作用域摘要。摘要只能核对字节和适用范围，不能证明审批身份。调用端须通过独立只读渠道核对请求、复核记录、历史归档和材料事件凭证，禁止从未受信输入自行派生批准依据。此层不接入生产发布。

```text
python -B wet_delivery.py --request request.json --sha256 REQUEST_SHA256 --evidence REVIEW_SHA256 --output detail.json
python -B delivery_ledger.py --view view.json --sha256 VIEW_SHA256 --archive INTEGRITY.json --seal ARCHIVE_SHA256 --entry RELATIVE_KEY --case request.json REQUEST_SHA256 REVIEW_SHA256 --output report.json
```

- request 指定 review、segment、facts、details、floor 等相对请求文件定位的原始输入。以 delivery_origin.check 验证来源集。--evidence 独立绑定该对象的复核记录。--entry 指归档 files 中的历史视图键。--case 可重复，缺省重放已核历史清册。
- reserved_conduit 只判读受支持原文、原生文字和引线关系、有限命中及范围。局部区间保留分段，矛盾、未绑定、部分未定不签全段。不得把附近文字或共线关系当整条证明。
- wet_delivery.query 只在完整内侧、低板、设备与来源成立时计算本场景。管长与线长分开，明确预留管的穿线预算为 0，实际穿线未知。几何可独立展示。一次引下，支承端部不重计高差。其他场景仍可走原入口。
- delivery_ledger.combine 复核历史视图并逐条重放，包含逐芯预留、独立恢复与原精度残差。unresolved 仅说明组合成员未覆盖，不能作为双材料完成率。未核整户范围、采购和实际预留不发布。
- audit 的上游应给出独立核实的最小有限轴段、分量和物理计量身份，长度用米，设备用个数，区间为归一化有理数。部分共管须先拆段。明确 shared_pipe 只合并等长同规格同实体的水平管段，保留全部占用者。parallel 需要独立实体。跨调用排重须绑定 prior 和 prior_pin。如整批撤去，不提交空清册。材料族不互授资格。
- branch_trace 的内部竞争观察保留几何交叉、T 形、投影与重合的区别。service_ranges 只输出独立研究候选，范围、材料或已有计量不明时不签恢复量。gap 的一次凭证只涉及单个缺口的一种材料。invariant 必须穷尽两组已核路径的排列与区间，保持实际回路未决。
- 未覆盖的图形、文法、承包边界、通用系统映射和来源安全仍须外部审核。信息不足保留 null 或拒绝，不能以本清册指示施工。
