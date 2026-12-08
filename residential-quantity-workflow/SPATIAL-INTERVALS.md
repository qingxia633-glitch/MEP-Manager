# 完整原生母线与分户空间区间 V0.1

`NativeRouteSpatialIntervalVersion = 1`。本入口供空间调查使用。输入是毫米 WCS 住宅调查快照与独立复核的区域资料。输出保存完整原生母线、设备及原始接触，另按区域和版本列出观察区间。既有住宅预算入口和正式 Builder 各自独立运行。

```sh
python -B residential-quantity-workflow/route_intervals.py --manifest project.json --regions reviewed-regions.json --output new-observations.json
```

### 输入与来源

`--manifest` 沿用住宅入口的版本 1、DWG/调查文件摘要、图签身份、毫米单位、实例作用域和设备词汇。程序核对图签与实际文件，读取宽窗内已采集的全部原生线路，再对完整端点运行住宅接触识别。设备位置采用原生 INSERT 插入点。V0.1 的原生线路输入限于住宅调查支持的顶层 ModelSpace WCS，嵌套符号接触保留完整成员路径。缺少可核验变换的块内母线不能作为顶层 WCS 输入。

区域文件含 `version: 1`、与快照逐字段相同的 `identity`、`regions` 以及可选的 `mounting_faces`。每个区域由 `id` 和 `version` 唯一定位。`kind` 取 `survey_window`、`dwelling`、`public` 或 `platform`。`basis` 记录调查口径。下面是一个同图调查窗的区域条目。

```json
{
  "id": "window-west",
  "version": "survey-1",
  "kind": "survey_window",
  "basis": "reviewed survey extent",
  "boundary": {
    "source": {"path": "reviewed-window.json", "sha256": "<file digest>"},
    "snapshot_path": ["drawing", "sha256"],
    "vertices_path": ["window", "electrical_wcs_mm_ring"]
  }
}
```

字段路径选择已审查文件内的原始数据。顶点按电气 WCS 顺序围合，可重复一次首点作闭合标志。仅支持单一简单环。重复顶点、自交、折返共边、零面积均不能生成有效区域。矩形调查窗的有效依据限于同图原生取证范围。建筑、公区及设备平台分别需要建筑配准依据；缺闭合边界或缺配准时保留原母线与未决分类。变更过的文件、外图快照、实例串用和重复区域版本会阻断输出。

建筑区域另给出 `registration` 文件及 SHA-256。其现行输入格式为已核验局部配准研究记录，包括 `inputs`、`chains`、分组见证 `rows`、正反矩阵、`candidate` 和 `common_projected_hull`。在 `boundary` 中用 `reviewed_registration_path`（两侧实例路径、正逆矩阵和已核残差上界）、`target_snapshot_path`、`registration_scope_path` 选择独立证据字段。入口复查所有底层文件摘要、两侧 DWG、实例路径、拟合与留出身份、矩阵、正反残差以及双侧留出凸包交集。已验证配准范围与调查区域分别参与分类。采用研究包中已复核的范围和残差界限。调查输入的采集、审核和字段语义是外部依赖；文件摘要用于复核字节完整性。

建筑区域通过 `witness_basis` 提供原生捕获及选点档案的位置、SHA-256 和两侧帧键。独立审定依据由运维和项目复核人在安装侧配置。查询账户只需读取已安装程序及登记记录。部署方须限制查询方对两者及父目录的写入和替换权限。程序复用受控文件读取器，拒绝重解析点和多硬链接文件。开发工作树可验证计算与来源绑定，生产权限隔离需在实际部署核实。

每个审定记录位于入口模块同级 `reviewed-spatial-selections/<scope-digest>.json`。文件名为 `key_of(scope)`，scope 包含 `drawing`（原生 identity 全部字段加图版 revision）和 `region`（id、version、kind）。版本 1 的记录保存 scope、按源目标顺序的 instances（file、snapshot、完整 INSERT 句柄路径 path）、frames，以及 boundary（证据 sha256、vertices_path、registration_scope_path、reviewed_registration_path）。`native_sha256` 来自独立保存的原生捕获索引，`selection_sha256` 来自同一审定范围的完整选点档案索引，覆盖拟合、留出组别及原生顶点索引。登记前须核对项目、快照、实例和区域适用性。查询入口没有指定登记位置或创建登记的操作。区域输出保存已核对记录的字节摘要。

程序复算实际文件中的原生顶点及其 WCS，按独立登记比对适用范围和两个预期摘要，通过后才计算建筑查询域。登记缺失、范围不符、档案或捕获未登记时，CLI 退出 2，不写结果。既有同图调查窗使用原生电气 WCS；缺少闭合边界的区域继续输出未决。

选点绑定组别、两侧图元及顶点索引。逐侧核对图纸与快照、完整 INSERT 链和 owner、成员有序几何签名及局部顶点，按层级变换复算 WCS。两侧复算点通过残差与适用域检查后才能用于空间查询。区域输出保存独立取证引用。小弧采用近端局部旋转和半角公式计算位移，小 bulge 的弧长用弦长与反正切级数复算。跨界求交沿用有限圆弧与边线的解析交点。

安装面证据可由 `mounting_faces[].source` 与 `record_path` 引用。该记录须含原生设备、候选安装面和观测到的母线端点引用。入口校验完整设备内容、母线身份、母线几何及同端点的原生接触。电气服务、实装面和物理端口仍须各自取得工程依据。

### 输出与几何约束

- `routes`、`devices` 按稳定身份键索引。键由项目、图纸、DWG 快照、空间、完整实例路径、owner 和 handle 生成，独立于窗口、区间和遍历顺序。母线保留完整原生实体、长度和原端点见证。区域结果按该键引用母线或设备。
- `regions[].routes[key].intervals` 中，`segment` 是原始图元段序号，`u` 是该段参数的分数表示，`t` 是按完整原生三维弧长归一化的区间。`start/end` 为 WCS，`length_mm` 为真实几何长度。`native_start/end` 只标识原始母线端点。内部顶点和切分点保留原来角色。
- `geometry` 表示对候选环的点位关系，`spatial_class` 同时受配准适用范围约束。枚举为 inside、outside、boundary、unresolved。只在正长度区间中同时出现内外类时标记穿界。点状相切可以产生切分点，其两侧仍按各自中点分类。
- `joint_spatial_sections` 按同一原生段的区间端点并集形成唯一切分，每段挂接各区域版本和观察行号。共边区间可以有两个空间引用。物理母线完整长度只保存一次。不同区域的观察长度不能相加作为材料用量；坐标重合的不同原生身份也不能自动并为同一材料。
- 直接支持 WCS LINE、水平开口 LWPOLYLINE（含正负 bulge）及具有正 Z 法向、原生圆心/半径/起止弧度的 ARC。直线求交及共边采用有理数；弧段先与有限边解析求交，再按有向扫角求弧长。反向查询沿同一规范方向计算圆弧切点。用 `native_segment_length_mm × (u1 − u0)` 可独立复算每段及其守恒关系。原始二进制浮点坐标无显示舍入，长度运算采用 80 位十进制工作精度，三角函数采用双精度。接触阈值沿用住宅入口 0.000001 mm。未扩展几何容差。尚未支持的曲线、孔洞和缺失几何保留未决。真实宽窗采集对弧线包络的完整性仍受上游限制。
- 整户预算覆盖率、正式导线、导管及采购量保留 null。本入口不读执行授权、不登记材料、不签发工程量。

### BX 调查口径及依据版本

项目位于兰州市城关区，研究图签日期为 2025 年 4 月。共享墙采用中心线作空间调查；其余外缘保留已审查的室内侧候选。入户门两门垛之间的 1200 mm 闭合线由软件派生。调查面积只描述该候选几何。项目安装合同附件中的 QD.004、QD.007、QD.008 分别按其配管、配线及灯具范围审查，施工责任与材料分摊仍需独立依据。

| 所核版本及范围 | 本模块用途 | 已取证字节及 SHA-256 |
|---|---|---|
| GB/T 17986.1—2000，提示性附录 B，B1.3 | 共有墙面积算法背景 | B1.3 条文摘录 `42d41da35a068ee1e0c7118ff1597b75e4da83a3b1e97fba547333e8bcd553c9` |
| 渝规资规范〔2019〕15号，§2.2.3.1–2 | 重庆墙中心线的空间算法参考 | §2.2.3 摘录 `5126fa54eb394bbe81b7de983260a0bbe1d054e4919d60907b8d3611894c4cbf` |
| GB 55038—2025，§7.4.2–4 | 住宅表、箱及分路背景 | 已取得的政府发布 PDF `2a80976f10d239c4210b8d975e026c6435dd69d7426c6ef7d4ab650832cf98c2` |
| GB/T 50856—2024，D.12 表 D.12.1 | 安装计量版本对照 | 已取得的政府发布 PDF `7046b744537cef540067a6efaf15a0ae77b7cd478fb233a9047165d9d770f3fe` |
| GB/T 50500—2024，§1.0.2–3 | 计价阶段及合同适用性对照 | 已取得的政府发布 PDF `60b329a188403c9ec4bcfb1335721fb6d7bb3107b62b95cc3cd5a286363f6c02` |

前两项摘要只覆盖本地摘录。产权面积、现场执行版及安装合同采用的标准版本均由各自证据核定。
