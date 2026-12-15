# 住宅沿板路径与逐次板顶高差 V0.1

## Contract

独立只读入口 `slab_transition.query(catalog, sha256, identity)`，命令行
`python -B residential-quantity-workflow/slab_transition.py --catalog plan.json --sha256 SHA256 --identity route.json --output new.json`。
只读已捕获的毫米 ModelSpace 原生电气路径及同户局部配准资料。计算**原生端部**平面展开与沿板事件，不执行贴墙端点替换、导线组合、合同计量、安装或签发。旧设计视图不调用此入口。

- 版本 1 catalog 绑定住宅 manifest、结构 atlas 与单段 case 三份文件的 path、sha256 和 scope。相对路径依所在文档解析。调用者独立保存目录摘要。只允许完整 identity 定位一条原线，含 owner、parent_path 和快照。核对项目图签、DWG、调查、层户、结构实例、配准原始记录、矩阵及留出范围。
- atlas 为独立摘录的结构观察，绑定结构 DWG 和结构图层位、标高基准。区域为有序简单闭环，单位 mm。普通区可显式扣除其他特定板区，空白不推定普通。支承观察为按两条对边围合的局部四边形，只认跨过第 0 与 2 边的完整过渡，端部落在支座、互相竞争、特殊构造或局部超界保持未决。
- 结构板顶只认本板层、同基准、同区域的结构标高原文。明确 m/mm，绝对值或由同一基准值叠加有符号偏移。厚度、梁高、建筑地面、房名不作标高。每个事件可回查区域、边线、来源及方向。
- case 绑定完整身份、原生内容、结构摘录和核对范围。给出敷设适用性、施工风险、其他路径及已含事件清册。摘要只证明所读字节，不能证明采集真实性、完整性或人员授权。来源摘录、物理事件归属和适用性需外部工程复核。输入不能授予任何正式资格。

### 原生身份与来源

- 以绑定的 DWG 快照划分数据库。电气调查声明使用非零十六进制 Handle，至多 16 个有效位，比较时忽略大小写和前导零。请求仍须精确绑定原始线路记录与摘要。结构配准目标在另一数据库，允许同号。
- 模型空间、线路、设备、图框、有身份的属性、块定义及其成员、标签实例和未支持的原生几何不得互相占号。块引用、所属记录、标签路径及配准路径是有角色的引用，允许多个实例共用同一块定义。独立声明之间即使内容相同也不按先后顺序消解。
- 核验属性所属实例、成员所属定义以及控制链。根实例及控制变换的复引须与原记录一致，允许省略扩展数据。仅有图签键值的历史输入仍校验其所属图框和来源，不为其编造属性句柄。显式来源与图纸、项目、版本、快照、空间、路径和单位须相容。
- 配准控制点按各自图纸核对路径、已声明对象角色与所属定义。同一实例路径上明示的 owner 必须一致。仅有坐标与句柄的控制引用不独立声明实体，不据此推断新成员。若显式声明实体类型或 owner，不能占用模型空间身份。
- 身份不合法时公开查询拒绝，不返回可追加值或试算合计。以重建所有摘要后的冲突、合法复引及跨数据库同号作为正反对照。校验范围限于已提供的记录，不证明未采集实体不存在。

## Invariant

R03 沿连续普通下凸梁同顶不加绕行。保留所有实际折点和有限弧。R04 按非空稳定板段顺序，累计相邻板顶差的绝对值，无业务阈值。仅相切不进入不计。共享顶点只记一次，同坐标往返按次记。R05 同一次事件的身份由路径、场景、前后区域、段序和区间位置共同确定。来源与升降方向须一致，不按数值排重。已含项只列一次，设备引下与独立竖段分列，均不加入本表预埋合计。只有原生已含的斜段获独立匹配时才能按其三维长度计一次。预算分量与通行净空、实际施工资格各自独立。

## Failure

错图、错实例、摘要、重复键、数值、单位或来源角色错误拒绝。缺完整空间、顶标高、两侧过渡、计量清册或有冲突时保留可核部分，未决部分为 null。无效及未支持的路径不拟合。候选投影不形成可用计量合计。无论结果如何都不改变历史覆盖率，不生成施工或材料授权。CLI 只新建，不覆盖。

## Acceptance

| 入口与变体 | 不变量和预期 |
|---|---|
| query 正例及 CLI | 独立合成 5000 mm 水平路径，同区、同顶梁、异厚同顶、单次下降及往返，断言每段、每次事件、来源、绝对值与合计 |
| query 几何 | 倒序、共线加点、同点往返、微小区间、平移转角、相切、顶点、弧和多区，按原生顺序，不合并不同经过 |
| query 空间与工程 | 共边、支承端、孔洞、重叠、缺证、超域、顶值竞争不能得到完整结果 |
| query 变异且重算封装摘要 | 外图、实例、来源、单位、基准、事件及方向错绑不能取得试算资格 |
| 明细与边界 | 已计升降不重复，加计与引下分列。斜段归属不明无合计。业务及执行授权全部为空 |

专项见 tests/test_slab_transition.py。另跑原住宅、固定契约和子用例、Pass4、Test 15、Golden、旧 Builder 对照。用真实样本核对原板区来源及正反例。既有预算、用途输出与冻结证据须保持原字节。

## 文件示例与复核方法

最小可执行示例见 `tests/test_slab_transition.py` 的 Transition.setUp、inputs 和 test_cli_and_output_collision。运行
`python -B -m unittest discover -s residential-quantity-workflow/tests -p test_slab_transition.py -v`。
catalog 必须与另行取得的原始文件 SHA-256 一致。变更任一来源需要从底层重新核对并固定，而非复用上次核对意见。

| 文件 | V1 字段和适用限制 |
|---|---|
| catalog | version、scope、manifest、atlas、case。后三项为文件引用。scope 包含 identity（不含 owner 和 handle 的电气图作用域）、building、revision、dwelling、floor、slab_level、datum 和结构图 structure（drawing_id、revision、snapshot、space、parent_path） |
| manifest | 原住宅项目、图签和调查。要求 window 户位。registration_sources 固定配准依赖。由 spatial 的 source_spatial 重取同层的 fit、holdout 两组点，验证矩阵、残差和正反凸包。全程须落在户位窗与配准域内，户位窗不代替产权边界 |
| atlas | version、scope、manifest_sha256、structure 文件引用、unit、source_path、target_path、frame_locator、origin_mm、zones，可另附 extraction 文件引用及其 source_files。仅支持与目标同轴的平移板图坐标，控制实例与板图实例须同父。板层和原生点选取、普通区范围、局部例外、支承类型及方向由独立取证者确定 |
| zones[] | id、kind、locator、vertices。slab 另给 tops，可有 thickness_mm、exclude。void 是未覆盖范围。downstand 表示普通同顶支承，interface 表示有两侧过渡依据的界带，unknown 不可直通。支承端部用有限直线封闭仅限核对范围，不作为实墙 |
| tops[] | kind=structural_top、zone、datum、locator、unit、value，可含 offset（locator、unit、value）。十进制原文字符串。偏移继承同板区同基准，来源区分绝对与偏移。不接受第二套矛盾上下文 |
| case | version、scope、完整 identity、native_sha256（原生记录 key_of）、atlas_sha256、scenario、basis、mode、risks、holds、ledger_complete、components。projection 只核投影。along_slab 需有独立适用依据、原始 CC 字段相容、无设计阻塞且现有竖段清册明确完整。施工风险与影响设计计量的 holds 分列 |
| components[] | 继承整个 case 身份。kind、唯一来源位置 source、带符号的 value 和 unit。included 或 native_slope 绑定 before、after 和 interval（离开与进入两端的 [段号,分数参数]）。device_drop 只在原生首尾分列。other 用 at 指定独立点位，处在事件区间内则未决。独立引下和 other 不纳入本表。未知、部分覆盖同一升降不能填成已含 |

## 分量和精度

约定 XY、Z 与长度均为 mm。原生 LINE 支持斜段，须有同段唯一对应事件及相同有符号 Z 差才承认已含。
支持水平开口 LWPOLYLINE（保留有向 bulge）、正法向 ARC。其他曲线、纯竖向原线及无法可靠切分的路径保持未决。
直线按有理数求交。弧段按原有限角域复算，角度及三角函数沿用双精度，长度工作精度 80 位。
角根合并、伪端点或角跨度接近浮点分辨率时返回未决，不能把短区当零。几何分辨率不用于过滤工程高差。

- sections 保留原生段号、局部 u、空间见证与真实段长。contacts 按原生段列有限交点，含端点或相切。sequence 只列稳定区，穿过同区支座时两侧可同名。events 记录相邻区或完整穿带，同顶的 delta_mm 为 0。穿带事件只证明过渡区间，不能定位施工折点。
- cumulative_mm 为投影逐次绝对差。included_mm 含原生斜段覆盖和另列已含两类。additional_mm 是尚需补入部分。trial_mm 为原生三维展开加另列已含再加尚需补入，等于基础路径和各事件恰计一次。不得将 trial_mm 再加到原预算中。
- verified 只确认给定来源和假设下本分量自洽。candidate 可核板区投影，不能据此追加。unresolved 表示投影累计也未闭合。未决项不补零。对外部原图摘录只核摘要、作用域和内部一致性，无通用 DWG 解析、证据签名或自动审批。没有对错层、特殊梁或改线的默认解释。
