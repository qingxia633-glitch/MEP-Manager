# 未标开关条件根数 V0.1

## 契约与信任边界

公开住宅入口的 `--design-budget` 视图可选 `switch_counts`，仅接受小写 SHA-256。
它在程序同级 `reviewed-switch-counts/<摘要>.json` 选择预先独立审核的预算解释。
查询者不能指定登记位置。部署前用实际查询账户核验程序、依赖、登记、源文件及各父目录的写入、替换及修改权限能力。
与 reviewed-budget-axes、reviewed-gap-budgets 等可信资料一并保护。未经核验不批准部署。

登记 version 1，kind 为 `unmarked_switch_counts`。绑定原清单 manifest_sha256、scope、body、window、
regions_sha256、spatial_project_sha256、budget_axes（未用时为 null）及一份带 path 和 sha256 的 source。
source 为同版电气取证 JSON，scope.identity 含 owner，DWG 对应快照，sources 回指当前 survey。
rule 必须为当前 RES-E-008 标注优先规则，heading 回指同版图纸项目说明的根数条款标题。clauses 按原文位置保存 notes 全文，count_clause 指定含有数量的原文，
application 限 `unmarked_lighting_switch`。原文适用范围、例外、同形图例及是否共相由登记审核人判读。
程序复核原文、数量及对象一致性，不执行通用中文条款推理。根数例外或控制假设无法排除时不得登记。

records 中每条解释须同时给出以下证据。

- route、switch、lamp 为含图纸、快照、空间、完整路径及 owner 的原生身份。
  end 为开关端，interval 固定整段 [0,1]。sheet_sha256 锁定转墙资料，无竖向记录时为空。
  两端唯一轮廓须与 incidence_by_existing_witnesses 一致。POINT、端子猜测无效。
- device_evidence 保存实例、定义及嵌套属性。switch_type 对照 legend_rows[legend_row] 单枚图符；
  switch_shape_witnesses 回指开关、标记实例与实际接触成员。closest_same_block_center_mm_and_handle
  须有同定义对照且间距大于符号直径，排除对置组合。未知组合不得默认适用。
- mount 保存原实例安装配置，unmarked_count 为本实例审核补充。原配置已有根数时必须相同。
  interpretation 仅 `single_symbol_shared_phase`，共相一根加 returns 条独立返回线，
  run 仅 `together_without_branch_or_extra_conductor`，limitations 列明例外、适用限制及待核项。
  capture_sha256 锁定本段采集，native 的 wire_type、wire_size 必须与 wires[handle].xd 和当前材料一致。

## 计算及失败处理

只有无有效、无效或竞争标注的未标段才能采用上述解释。先复算原配置，再仅在本次安装副本补入审核根数，
复用 count_evidence。原 count_evidence、标记和系统行不变，新增行内 switch_count 保留登记、原文、表达和限制。
错源、重复登记、直接标注或竞争根数拒绝本次申请。缺登记维持原视图。更换来源须重新审核。
控制、端子及回路保持原证据状态。不得仅凭设备名称、系统行、原生自身字段或来源摘要推定根数。

完整路径仍须独立满足竖向、使用空间和材料竞争要求，整段仅列条件栏。
代理、敏感性、重合或未解决构造不增加完整条件覆盖率。switch_count_sensitivity_m 和自身字段敏感性是两类对照，
不得相加。无正式签发或采购权限。多引下有新增完整成员时 wire_combination 和对应见证均须另绑定
switch_counts 摘要及当前引下资料。成对断口的 combine 也须绑定该摘要和完整 prior 集合。
非完整候选不修改组合凭证，恢复分量仍独立一次。

## 验收

在仓库根目录运行 `python -B -m unittest discover -s residential-quantity-workflow/tests -p test_switch_count.py -v`。
使用无私有资料的独立对象复算、错绑及多引下与断口组合对照，并保留住宅全量、固定契约、Pass4 和 Test 15。
旧视图不含新键时 JSON 和计算书须逐字节保持。
