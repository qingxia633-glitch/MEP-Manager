# 成对断口设计导线预算 V0.1

## Contract

原有 `run.py --manifest PROJECT --dwelling NAME --floor FLOOR --design-budget VIEW --output book.md` 不变。输出扩展名可选 `.json`。在 VIEW 中增加可选的 `paired_gap`，值为安装侧审核文件原始字节的 SHA-256（64 位小写十六进制）。未提供时沿用原输出。

一个视图限一组同顶板、同根数、无附加引下的单跨避让，另需一组同版对照。查询只能选择已登记的条件。安装侧在程序旁的 `reviewed-gap-budgets/<sha256>.json` 保存核图记录。查询账户不得写入或替换该目录、程序、依赖及相关父目录，亦不得修改这些访问权限。隔离安装验证仅供设计试算，生产部署前须实测权限。私有记录和图纸不入库。

审核文件格式如下。

| 字段 | 内容与约束 |
|---|---|
| version, kind, scenario | 整数 1、`paired_gap_design_wire`、`same_slab_cc`。审定为同顶板同轴连续同行，不加交叉高差、分支和灯尾 |
| scope, body, window | 与设计视图完全相同，包含图纸版本身份、户位、定位范围和区域版本 |
| manifest_sha256, survey_sha256, spatial_project_sha256, regions_sha256 | 项目清单、原生调查、空间清单、区域集分别锁定 |
| pair, control | 各含 ends 两项与 crossed 完整身份。每项绑定 route 完整身份、end（start/end）和 wcs 三坐标。沿用原生 WCS 入口支持的实例范围 |
| lamps | 按母线完整身份排序，对应两个外端的普通灯完整实例身份 |
| material | model、section_mm2 字符串、正整数 count、basis（direct 或 conditional）。两侧须同证据级别并分别通过自身字段和根数检查 |
| observations | 非空的既有断口核图来源引用。逐条绑定图纸身份、source、observation_field、source_index、snapshot_field、count_clause_field 和原文 count_clause。文件引用含 path 和 sha256，字段索引为字符串数组 |
| combine | 可选的同场景共存记录。prior 应列出本对以外全部完整条件段的唯一身份，wire_combination_sha256 锁定原有多引下组合文件，无需该文件时用 null。记录缺失时保留逐段和成组值，跨组合计留空 |

核图来源与来源索引相对于登记目录寻址。核图报告中 original 为图纸身份，观察项含 endpoints 和唯一 finite_crossings（handle、t、u）。native_geometry 相对核图报告寻址。该几何文件的 snapshot 与 source_sha256 分别绑定图纸身份和来源索引。native 与 independent_pattern 各提供 handles、before、after、gap_m、along_gap、along_crossed，可附 distances_mm 和 crossing。原文适用性由核图记录限定。程序核验原文、定位、原生几何与现有条件根数规则，不从文字猜测跨回路关系。合成示例见 `tests/test_paired_gap.py`。

## Invariant

按完整原生身份和端侧规范排序。两个开放端、横跨对象及预算场景生成稳定的无向恢复标识，与观察次序、文件路径和调查区域无关。原生段各计一次，恢复单线米为端点直距乘同行根数。原生段沿用现有逐段计算，汇总按未舍入值进行，计算书展示六位。原段和恢复线都须全段取得户内及配准资格。

`summary.paired_gap` 保留交点、同图对照、空间区间、来源、恢复量及成组量。`wire_materials` 的 direct_m 和 assumed_m 只含原生段，recovery_m 单列一次，combined_m 在独立相容条件成立时含该恢复量。一般相容标志仍适用于全方案，多引下的导线特例见 wire_combination 和 paired_gap.combination。恢复不增加母线或电气边，不改变回路、导管、合同、预留及采购量。原段的导管候选和适用性仍分列。

## Failure

错图、错源、竞争端、材料或根数不一致、重合、多跨、区间出界、配准不足均不得解除阻断。只处理当前调查内可完整复算的平面直段场景。其他互斥方案须分开运行，禁止累加。审定来源冲突时拒绝该视图，无此选项的原调查可单独重放。

## Acceptance

运行 `python -B -m unittest discover -s residential-quantity-workflow/tests -p test_paired_gap.py -v` 和住宅全量。真实对照分别复核未启用视图的 JSON、计算书原字节与启用视图的原生段、恢复线、同图对照和材料合计。正式回归另含空间配准、几何、固定契约、Pass4 全量及 Test 15。
