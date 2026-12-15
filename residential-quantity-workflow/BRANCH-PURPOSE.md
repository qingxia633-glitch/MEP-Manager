# Residential Branch Purpose Candidate V0.1

## Contract

独立执行 `python -B residential-quantity-workflow/branch_purpose.py --catalog project-catalog.json --sha256 PIN --identity route.json --output observation.json`。
只读一个完整母线身份。API 为 `query(path, pin, identity)`。不修改 run.py，不接受预选设备、预制接触表、目标用途、数量或审核状态。
调查范围内的原生线与所有设备重新执行 endpoint_contacts。返回原向两端轮廓见证及设备候选、用途集合、竞争或缺证、来源与权限边界。没有 Candidate 到生产授权的转换。

**信任边界**　输入版本 1。PIN 是调查者另行固定的项目资料与解释词表文件 SHA-256。复用项目 manifest 的图框、DWG 和 survey，补充 observations 是同快照离线原始摘录。所有文件引用均为 path、sha256，相对路径从引用文件所在目录起算。调用者应把调查来源及词表一起留档，与出图及原始采集核对。摘要证明字节一致性，不认证提取人、不证明语义经工程签署。由同一人改写数据、解释和全部外部摘要不能取得可信资格。仅在已有项目解释范围内查询，无跨项目通用字符词典。

## Invariant

- 复核项目、图号、图框、版次、原生空间、实例路径、owner、图纸快照和采集。当前只支持根空间线路，块内接触保留完整 INSERT 链及定义。唯一且可见的实际定义才能参加。显式动态实例、匿名未解析变体不推断。
- 区分实例 ATTRIB、内部 INSERT 属性和 ATTDEF。隐藏标志表示属性标志，不等于现场出图可见。根实例的设备编码可作为旁证；隐藏的内层默认名称不决定角色。按局部几何与实际可见属性联合筛选图例。几何差异只能按有独立大样原文的明确别名提出候选，必须输出差异。多行同族保留变体，不能冒充唯一子型。
- 本地作用域使用已定位的房间参照与逐实例对应。项目规则采用受限角色配对和逐条原文定位，不按图层或单个字符给答案。大样只支持同一适用场景下的候选。正反解释并存，不能把“分路供电”当作同一回路证明。

## Failure

输入、摘要、版本、作用域主键或身份损坏拒绝，输出只允许新文件。缺端、多设备、POINT、缺少或错配的属性、图例、空间或条文时保留证据并返回未决原因。不能静默挑一个解释。动态块只记录可复核的实际路径，不跟随未取证的可见性切换。结果恒为观察，不含工程量、实际接续、回路或材料签发。

## Acceptance

| 入口与不变量 | 正例与反例 | 预期 |
|---|---|---|
| query，完整身份与原向轮廓 | 换句柄、平移旋转、端别反向；替换设备、改 owner、父路径、成员类型 | 等价变换保留角色，错绑拒绝或未决 |
| query，实例到图例 | 同形不同属性、隐藏默认、缺失、重复、相似字符、跨项目、重排图例 | 只保留有证据的变体 |
| query，设计范围 | 同版原文与大样、错版、否定或无关文字、异区、竞争 | 不按图层或接触补证 |
| CLI，副作用 | 单端、空端、多设备、重复输出、损坏摘要 | 无资格，不覆盖已有文件 |

见 tests/test_branch_purpose.py。验收使用公开 CLI、独立真实线对照、原住宅全量、契约及子用例、Pass4、Test 15 和冻结清单。无施工计算、物理单位转换、Builder 或旧量迁移，相关义务由原入口回归。

## 数据形状与复演

- `--identity` 为 project_id、drawing_id、snapshot、space、parent_path、handle、owner 组成的原生身份 JSON。图框与清单取自同版现有项目，version 1 的 survey 和 manifest 都需具备。输出所列路径与摘要供核查，含原始位置和材料观察的文件按私有证据保存。
- catalog 的 drawing 复核原项目图框字段。manifest 和 observations 为文件引用，sources 是补充来源引用表，逐文件复核。observations 中的 drawing、frame、survey_sha256 将摘录关联至原生调查，sheets 对应图号和图签。texts 是带 h、sheet、frame、revision、text 的定位原文。topics 以完整定位记录的 key_of 为键登记项目解释的 topic 与 uses 列表。解释及选择的局部房间须由制表人从原图核对。该层不能自动校正文义翻译或证明全图无其他变体。
- symbols 按实际 INSERT 句柄保存 definition（采集定义的 key_of）、attrs（h、owner、k、v、flags）和 shape。legend 为 label 定位、insert、attrs 和 shape 列表。端部叶定义从采集复核 shape。零基点 XY 平面内按成员类型、局部数值排序至小数七位，仅作符号筛选。直线和实体取顶点 XY，点取 XY，圆加半径，弧再加度数，多段线取闭合标志、顺序 XY 及各自 bulge。轮廓接触仍用原精度和原容差。DXF 图例归一化、图签、行号和原文抽取属于供证步骤，程序不解析 DWG，不以文件名判断用途。
- meanings 逐项绑定 label、role、外层 instance 键值及 visible 键值列表。spec 引用独立规格说明，异形还须 alias、alias_shape。zones 按 name、use、label 及 members（identity 和实例 native 摘要）约束候选范围，不承担房间产权或安装侧审批。
- rules 每项为 roles 两种设备角色、use、purpose、basis 原文定位集合。lighting_control 需 control，local_bonding 需同张图的 detail、bond_box 和对应 lamp_pe 或 socket_pe，supply 需 feed，other 需 specific。补充引文也要匹配主题和适用范围。competition_only 只作竞争解释，单独出现时状态缺证。项目字典可有多个解释，不能提供线路到用途的答案表。详细合成输入见专项测试的 setUp 和 make_device。
- 状态为 SUPPORTED_CANDIDATE、AMBIGUOUS、INSUFFICIENT_EVIDENCE。候选清单须与状态及 missing 一起阅读。仅表示调查窗口中可复算的图形与设计关联，limitations 保留未获取或不可复算的图元，不能据此认定没有其他设备。

## 来源身份与引用

- 本入口直接解析的 JSON 在每层拒绝重复键。symbols 只允许投影已采集 INSERT 与原属性，图例插入及属性须与标签同源。
- 先逐项核验原生声明，再匹配图例和引文。身份键为 DWG 内容快照与 Handle。十六进制句柄按数值归一，合成样例的非十六进制标识按原串比较。图号、空间、实例路径、来源别名和记录顺序都不能把同一快照中的冲突拆开。
- 线路、设备、块定义与成员、实例属性、图框及属性、文字和图例对象分别占用身份。texts 与图例标签均为声明，同一文字只登记一次。多个规则、房间或规格说明可引用同一条完整原文。图框复引须同图，属性复引须同框同值。块定义可复用，外层实例投影和配准路径是引用，不产生新原生实体。
- 未提供来源对的文字和图例标签归属主 DWG。外部资料用 source 指向已核验的 catalog.sources 条目，同时给出相同的 source_file_sha256。独立数据库要求该条目为 .dwg，不接受导出表或 DXF 作为新命名空间。扩展名不证明文件内容或摘录真实性。显式 snapshot 须匹配来源，版次、项目、楼栋及图签仍须适用。现有 sheets 每图号只有一个图框槽，同号异库不能混填，主图号不可改绑。不同来源库可合法同号，共用字节的别名不能拆库。
- 只核验现有采集与摘录提供的身份。图元冲突拒绝或保留缺证，证据清单冲突时不给出候选。补齐摘要不消除占用冲突。合法定位不等于真实电气连接或材料、预算、执行资格。上述约束不替代原图复核。
