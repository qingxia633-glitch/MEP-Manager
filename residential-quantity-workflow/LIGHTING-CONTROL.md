# 住宅照明控制支路 · 方案 A v0.1

## Contract

设计预算视图可选 lighting_control，传单个本地独立审核 SHA-256 或至少两个不同审核摘要组成的列表。
reviewed-lighting-controls/<sha256>.json 随程序只读，查询账户不得写、替换、改权，包括上级目录、程序、依赖与来源。登记和生产部署另审。
每项各选一条原为部分覆盖的住宅照明开关支路。登记绑定原清单、完整旧视图、原生线路、安装侧和灯具、原始设备参照、审查人、用途、逐条说明和原文、用户决定、标高换算文件、原预算清册与全程同行根数。外部文件均按文件及其内容摘要读取。
用户预算解释只适用于后台 FC、无另行设计指示的住宅开关控制支路。系统表达单列，不能推定回路、控制配对或施工做法。
复用分段入口重新查证双端、贴墙点、图形中心、路径、安装依据、两种板区投影及旧视图。V0.1 限平面直段、有底边代理、无明确局部指令或额外支路规则的场景。其他场景不借此放行。

## Invariant

旧几何与原文只读。方案 A 排他选用换端水平路径，CC 至墙，WC 一次引下。
同一高程系中，引下等于安装处上层结构板顶减本层建筑完成面再减安装高度。两种零点须各有来源及换算关系。
依实际经过顺序、前后板区、有向支承边和来源将两种参照下的事件一一对应。记录交点，逐次计板顶高差绝对值，无阈值。普通同顶下凸梁不绕梁。回穿另计。
只对已核查的范围计量，清册排除已含三维、显式竖段、灯具引下、转墙补段、断口及其他已计事件。历史代理、敏感性与方案 A 互斥。
只给条件导线候选。原有管材竞争、合同项及施工风险独立，采购、签发、实际控制关系均不授权。

## Failure

错源、跨户、错端、材料或根数竞争、相反设计、未审核说明、未覆盖全程、清册冲突或旧凭证复用拒绝。未通过下述同顶核验的支承带端点、事件缺证或对应不唯一时不产生全段及累计值。未选 A 时旧输出保持。
组合必须重核全部引下设备、计量参照、空间互斥、根数及断口共存凭证。未取得组合依据不得发布跨组合总量。

## Acceptance

单测覆盖来源替换、错误适用系统、显式反向、参照及标高错绑、相同数值异基准、有依据换算、同顶过梁、升降和往返、事件歧义、已有分量、直接及条件根数、旧组合和区间冲突。
隔离验收经设计预算入口比较原样、受控候选、支承端部未决及错误凭证。复核全部旧成员及一次独立恢复。真实试算不构成登记。

## 审核资料及事件方向

同目录 context-<key_of(项目清单摘要)>.json 独立锁定项目全文捕获（图框、系统行、图例及模板）和逐条处置。逐段登记不能变更该基准。
本平面特殊指令不可按通用说明排除。其他出线须有异回路、用途、同排文字及图号依据。无法归类的新说明退回审核。用户原话仅认原封存版本。
建筑、结构总说明和楼层表分别校核原图摘要、只读提取件、文字与插入实例。零点差以结构减建筑换算到建筑基准。视图的安装侧、设备、层号、板区和图例索引仍需独立一致。
原生与换端的 sections 按 CAD 顶点顺序保留实际交点，events.by_kind 从灯心起排到开关，正值为上升。成对的原始观测仍保留原查询的 pending。计量归属只看外层 accounting，每次穿越仅计算一次。
材料合计采用原生身份去重。候选方案不得叠加原生水平量、旧代理或其他测量配置。无新增可信登记时原视图可继续使用。

## 相反指令与零点来源复核

- 先校验全文及处置摘要，再复读原文。一般性处置、消防或保护背景不能抵消同条的另一条路径指令。核查灯和开关之间的说明、控制支路、明敷、禁止暗敷、排他及替代路径，含未分配的对象指令。纯根数图例、灯具末端软管和明敷时的保护要求，仅在其自身范围内解释。其他出线仍须独立的图号、回路、用途及同行证据。
- 该筛查是保守准入检查，不能替代审核人对上下文、拆行和新表述的审查。未能证明相容的说明不得登记。一般施工说明与设计敷设指令有歧义时返回审核。
- 建筑、结构总说明与楼层表分开核验完整零点语句、绝对标高填值、所属对象和来源。无歧义的 ±0.000、DXF %%P0.000、全角数字可识别，非零、多个标高、否定、错楼、错层及另一个实例的同值都不能替代。换算为（结构零点绝对标高 − 建筑零点绝对标高）× 1000 mm/m。结构说明与楼层表须互证。
- 仅接收本版已核验的图式。建筑说明第一页采用平移块、共同根插入及矩形裁剪，结构说明采用同布局正向视口，楼层表采用同定义、同插入及独立竖向档案中选定的层行。复核图号、子项、版本及图纸与提取件摘要。表内坐标的 1e-9 图纸单位仅用于十进制与浮点导出的表示差，不放宽几何接触容差。其他图式不推定适用。
- 合法方案仍仅产生隔离条件预算。上述检查不授予施工、采购、真实登记或正式工程量权限。

## 一般说明的排除边界

- compatible、other_system、other_circuit、non_route 仅记录处置。没有独立出线凭证时，四者都须核验完整原文。逐句识别已支持的保护措施、其他供电范围、材料说明及根数图例，任何未识别的余句均退回审核。同一说明的否定、全称或强制路径不能由背景词抵消。即使重新生成项目摘要和处置摘要，也不允许直接采用。
- 本版只处理已核验的有限说明格式。针对明敷条件或板内暗埋管径限制换行的情形，需要同图框、相同处置范围、唯一相邻下行和完整的条件前后文。首行或续行同高多项、隔行或横向漂移达到局部行距时均退回审核。位置只用于核对阅读顺序。不得靠数组顺序或仅靠邻近认定连续。没有条件前文时，单独的梁底、吊顶敷设不能当作一般保护说明。
- 未分配的导管说明及未判明的特殊路径仍退回审核。独立出线须按同图同排的回路、用途与敷设字段验证。用途与另一条已采集 WL 行等近或更近时，不得用作排除凭证。新表述可能需要重新核图，不能由程序自行把未知说明列入背景。上述分型仅用于筛查，不生成设计指令、材料资格或预算量。标高和计量公式不变。

## 普通同顶支承端和多成员校验

- 端部特例沿用 lighting_control 审核，使用可选 endpoint 文件与摘要。绑定原生目标、设备、安装端、参照摘要、结构实例和路径。原生及换端投影均须仅有两段、同一普通板区、开关在带内、实际经过同一条长边，保留两处交点。图示方向均可。原有完整穿越继续按逐次有向事件处理。
- 结构证据包括登记覆盖的原图、板梁同顶原文、楼层表和另一张结构图同层复核、板图支承双边与梁图同定义线和本跨截面。仅支持经过审核的竖排图框、同向同基点定义、简单楼层图名、局部截面直接标注及明确普通板区。同审核目录的 bearing-<key_of([清单摘要,结构作用域])>.json 单独锁定板区图集、原始提取、梁图提取和梁图原件四个摘要。替换抽取后重算支路摘要不能覆盖该基准。按本跨包围框外扩一个梁高核查定义、平面和模型空间的可见附加文字，疑有偏移、改道或其他未分配说明均退出。位置仅用于复核。图框范围、采集完整性、注释裁剪及无局部例外仍须在独立审核中成立。未能判明梁顶、两侧板顶或存在局部偏移时不签发该证据。
- 整个支承带必须在同一普通顶面区内部且不接触其他板区或空洞。允许的划分仅在该直段内部改变交接位置。水平两段之和恒等于原换端全段，板顶不变，开关底边相同。任何改变走向、标高、下引或增加其他路径的解释均不适用。另一边仅为高程佐证。保留 projection_issues 和 terminal，不生成完整跨梁事件，不放宽几何容差或批准施工。
- 多项按摘要排序并各自重放。禁止重复摘要、同一母线多选。导线组合 lighting_control 及断口 combine.lighting_control 必须各自绑定全体已选摘要的有序列表，单项仍为字符串。组合证据逐项绑定设备、线路、场景及审核摘要。所有引下设备须独立，原生和转换包络逐对分离。其他交会方式待另审。断口只按已有恢复身份计一次。
- 单项失败延续旧拒绝方式。多选有成员缺证时以 pending_controls 列出未成立摘要，保留合法独立行，不使用组合凭证，不出组合总量。凭证错绑拒绝。导管方案仍独立，compatible_combination 不能用来授予导管资格。验收需覆盖双向、单边、同值异图、梁顶偏移、局部变标高、反序、旧凭证、缺成员及独立恢复。

### 梁图层号和板面归属

- 住宅层 floor 指房间所在区间。只有经独立核图确认按结构楼面编号的梁平法图，才按结构作用域中明确给出的 slab_level 校验图名。既有相邻层检查只限制可支持的楼层关系，不生成梁层号。简单数字层与闭区间之外的屋面、错层或特殊层另核。
- 原 bearing 语料的四个摘要不变，另须由同一独立审核方提供 level_link。convention 固定为 structural_floor_surface，drawing、title、frame、path 绑定已核梁图及平面实例，table 为该图幅层表插入句柄，storey 和 surface 为目标结构层号及其楼面下界文字句柄，slab_level 须与结构作用域一致。旧摘要或支路自述均不能代替层义审核。仅本端部特例需要，未补证不签发。
- 支持同定义坐标、同单位、层号与结构板面标高错行排列的复用层表。核对图幅内唯一表实例、可见表头、零点原文、住宅层与上下界跨图同位同值，并确认上界在目标层号下方且中间没有其他层号或板面。只按本图表式复核，不能从同截面、同位置、相邻层号或缺少偏移文字推定梁高程。图框范围、表式及楼层命名依据仍须独立核实，不得用模拟审核作为生产登记。

## Explicit drawing count on one straight control run

Optional `explicit` review, mutually exclusive with overlap and support-end overrides. An independent manifest/route authority pins the decision document, its quote, the count, both ends, the full interval, the conflicting observation and the exact review. Require a unique visible INSERT and owned N attribute, one native back link on this line, compatible model and section, and a review excluding contrary instructions, other uses and splits. Only the conductor count is displaced. Retain the source count, status, window gap and raw FC. Never infer full coverage from marker position alone.

For a retained local observation gap require the full same-instance survey, body containment before and after end substitution, registered wet boundaries, wall and legend, and a fresh structural projection. Accept only a single ordinary slab outside the separately corroborated finite beam with positive clearance. Resolve possible registration ambiguity only with common-top evidence for both sides and beam, unchanged plan, drop and event ledger. Reject tangency, actual crossing, uncertain side, height change, missing evidence, duplicated events or a stale combined review. No fabricated crossing, extra pipe, construction, procurement or formal grant.

Acceptance includes both count directions, wrong owner/interval/material/authority, changes of level, window, installation and overlap controls. Withdrawal must allow the previous independent selection to be replayed without releasing an incomplete total.
