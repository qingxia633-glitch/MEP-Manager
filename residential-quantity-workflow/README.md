# Residential Quantity Workflow Entry v0.1

## Contract

Run the same internal budget entry for a selected project drawing snapshot, building, floor and dwelling locator. The input is a verified full-window native survey, a bounded spatial evidence report, a reviewed project parameter profile, and the versioned residential rule library. A locator may describe a verified window or a panel and dwelling label. A native survey must include the entire observation window, including short lines, side circuits and competing devices. No list of target routes, quantities or expected answers is a selection input.

## Invariants

Each route retains its source identity. A nested graphical LINE and a connection POINT have distinct evidence. A drawing contact cannot authorize an engineering port or a circuit. Competing materials, unknown finish levels, wet rooms, unbound panel dimensions and open ends remain visible. Each budget scenario is independent. The contract budget, physical procurement, and formally issued quantity are separate. The application produces internal evidence only.

The entry also discovers native CIRCLE perimeters from the verified block tree without a list of expected members. It requires an explicit `hidden: false` on the member and each enclosing INSERT in the survey. It measures the 3D distance to the circumference in drawing units using the native centre, radius, block bases and complete INSERT chain. The supported circle plane is local XY with a verified +Z normal. Reflections and rotations are supported when every step preserves circularity in XY. Unverified visibility, unsupported planes, non-uniform XY scale and incomplete circle geometry yield a member-specific limitation. The contact threshold remains 0.000001 mm.

## Failure

Reject incompatible identities, changed source files, unsupported versions, ambiguous anchors or malformed geometry. An unproven dwelling outline is reported as a candidate partition. Incomplete local evidence blocks the affected component. Use a new output path for each run.

## Acceptance

Use the same command and profiles for two dwellings. Compare the native inventories, conductor bindings, complete-precision lengths, open ends, budgets and exceptions against independently frozen observations. Verify the change in nested LINE contact separately from budget changes. Test transformed geometry, near misses, competing devices, incomplete geometry, file identities and the formal-quantity boundary.

## Running the CLI

From the repository root, run

```powershell
python -B residential-quantity-workflow/run.py --manifest project.json --dwelling unit-west --floor 4 --output review/unit-west-4.json
```

The manifest supplies the project, drawing, snapshot and building. Change the locator and floor selectors for another surveyed dwelling. File references use `{"path": "...", "sha256": "..."}` and resolve from the manifest directory. Both dwelling replays use identical source files. Pass a fresh output filename.

| Manifest field | Input and validation |
| --- | --- |
| `version`, `rule_version` | Entry version 1 and the residential rule catalogue version 1.0. |
| `drawing` | `project_id`, `drawing_id`, `snapshot` (SHA-256 of the DWG), `building`, `revision`, `space`, `parent_path`, `unit`, and `frame_tags` mapping the native drawing, building, revision and unit attributes. This entry supports top-level ModelSpace wires in mm. |
| `sources` | Pinned DWG, full-window survey, rules and parameter profile. The optional spatial report is bound to the electrical snapshot. Supply its architectural and structural DWG and registration-source pins under `registration_sources` and its two transform keys under `registration_selectors`. Supporting survey pins belong in `survey_sources`. |
| `dwellings` | A locator name maps to `floors`, a `system` profile key and a `locator`. Use a verified WCS `window` or an independently paired native `panel` and full `label_path` with `apartment` and `partition_axis`. For label/panel mode the pinned `anchors` source supplies a snapshot and a reviewed panel-to-label map via `anchor_fields` path tokens. The CLI reads this relation before discovery and rejects a swapped panel. Twin-panel partitioning yields research candidates only. |
| `vocabulary` | Project-sourced device attribute values and layer roles. Supply `device_layers` to keep unclassified native equipment. Multiple candidate roles and unassigned components remain review items. |
| Parameter profile | Bound to `project_id/drawing_id/snapshot`. Use `floors` for scoped levels, slab alternatives, finish and mounting sources, contract items and individual assumptions. Use `systems` for circuit, material, product basis and diagram evidence. `evidence_files` bind underlying documents. `confirmed_planar` locates source records checked against each discovered route and the selected instance. |
| Native survey | Contains native frame ATTRIBs, ordered wire vertices, bulges, owner and XDATA, equipment and annotation INSERTs with actual ATTRIBs, definitions and transforms, and the acquisition window. The anchor mode also requires the label INSERT chain. Previous finite-outline observations can supplement freshly computed LINE, POINT, CIRCLE and finite polyline arc contacts. |

Run synthetic tests with `python -B -m unittest discover -s residential-quantity-workflow/tests -v`. Each published output filename is exclusive.

The inventory keeps scope dispositions, native lengths, source attributes, marker bindings, native device identities, open ends, overlaps, gap candidates and geometrical limitations. The spatial result carries valid segment intervals and wet-room evidence. The `rule_applications` index lists all 31 rules with their source status and matched route handles. A rule without a matched handle has no counted application. The budget carries per-route material and count provenance, component formulas, scenario subtotals and unresolved rows. Slab alternatives, count alternatives and gap alternatives describe separate scenarios.

Project preparation supplies a checked native survey, applicable level and system profiles, source pins, a local registration if available and a verified dwelling locator. The entry accounts for source loading, inventory, projection and arithmetic separately. A run that reads pre-acquired data reports CAD host acquisition time as null. An external reviewer must establish actual project execution applicability, legal boundaries and material issue authority.

The partition axis is part of the reviewed project locator. Independent source evidence must establish that direction. A component assigned solely by its side of the cut remains a candidate. An ordinary-finish scenario requires the equipment point within registered coverage and outside every supplied valid wet-room outline. Each convex outline must follow its native cyclic boundary in either winding, with distinct finite vertices. A malformed or self-intersecting outline leaves ordinary-finish use unresolved. The output identifies the offending record. A positive wet-room observation from another valid outline still applies.

At each native route end, `contact_evidence` separates the count of distinct devices from the count of verified members. Repeated identical outline observations share one witness at the same device and full member path. Different member paths retain their own witnesses. Conflicting observations remain in `outline_conflicts`, with their source contents available for review. Contact describes visible geometry. Physical ports require separate evidence.

For a CIRCLE, `circle_members` retains native and transformed geometry and the endpoint residual. A corroborating historical observation is attached to the same member as `reported_observation`. A disagreement on that member is retained for review and excludes that witness from the contact count. Other independently verified members remain available.

A nonzero bulge on a visible planar LWPOLYLINE or 2D POLYLINE identifies the finite arc from that vertex to the next. The last vertex contributes an arc to the first only on a closed polyline. Each `arc_members` witness records the device and nested member path, ordered vertex pair, native and transformed endpoints, bulge, signed WCS sweep in radians, closest position, segment parameter and 3D residual in drawing units. The route, end, drawing, snapshot and survey digest qualify the witness in the enclosing output. Uniform XY scaling and reflection through nested inserts are supported. The legacy POLYLINE capture must identify a simple 2D polyline. DXF header flags (70), smooth surface type (75) and all vertex flags (70) must be present and consistent with closure and simple vertices. Missing or fitted geometry remains unresolved. The same 0.000001 mm threshold applies to the finite arc and its endpoints. Unsupported planes and transforms remain unresolved. A finite arc is also unresolved when the residual and its transform error bound straddle the contact threshold. The bound is stored with the observation. A legacy member-level observation can corroborate multiple native segment witnesses and is attached once. Contact establishes a geometric observation only.

The design budget independently replays its frozen window using the original contact discovery scope. Current conditional coverage uses all supported native contact evidence. When a prior capture lacks the legacy mode fields, place its verified file reference in `survey_sources`. The replay checks the original bytes against the historical digest and compares the entire parsed survey to the updated capture, permitting only the additional mode fields on legacy POLYLINE members. Both views apply the same budget rules.

A conditional gap trial additionally requires matching independent bounded-pair evidence in `conditional_gap_sources` (same drawing, snapshot, space and path). The source contains the two endpoint identities and one finite crossed edge. Discovery still enumerates all geometric gap candidates. The measured line count must qualify on both parents before the component can contribute to a scenario. Overlap between two incompletely classified material items remains a review issue.

### Internal planar budget confirmation

The floor profile supplies reusable project measurement rules. Native fixture roles, material fields and directly bound count marks provide object-level design evidence. A lamp-pair calculation under the CC planar rule can proceed conditionally across qualifying dwellings. The `internal_confirmed` classification additionally requires an instance-specific source record.

When a bound count mark and the native wire count disagree, the planar path can retain its instance confirmation. Both conductor lengths remain conditional in their respective scenarios. Each scenario sums its confirmed wire components in `confirmed_wire_m` and returns `null` when it has none.

Use `confirmed_planar[].evidence_ref` with a file path, SHA-256 and `row_handle`. The profile can list documents used only for instance confirmation in `confirmation_sources`. A missing or changed optional document leaves independently calculable amounts conditional. Files declared in `evidence_files` also serve as required project inputs, including in older profiles. Failure of a required source stops the run.

In the pinned JSON document, a member of `rows` must match the discovered `project_id`, `drawing_id`, `snapshot`, `space`, full `parent_path` and `handle`, plus the selected `building`, `floor`, `dwelling` and verified `locator`. Use the same string identifiers as the drawing and dwelling profile. The record carries the following engineering decision and conditions.

```json
{
  "decision": "internal_budget_confirmed",
  "rule_id": "RES-E-003",
  "conditions": {
    "laying": "CC",
    "path_basis": "native_planar",
    "same_ceiling_plane": true,
    "no_extra_rise_or_detour": true
  }
}
```

An optional `record_id` can locate the observation. The reader checks other rows in that instance scope for competition. Output `planar_confirmation` retains the source pin, row pointer when available, and the decision or reason. A matching file digest verifies content integrity. Formal issuance and procurement stay outside this entry.

Use the [native route spatial interval entry](SPATIAL-INTERVALS.md) to compare complete survey routes across reviewed region candidates.

Optional [local switch-drop evidence](LOCAL-VERTICAL.md) adds mutually exclusive vertical geometry studies to the unissued budget.

## 单条原生母线的电气关系查询 V0.1

`run.py --manifest PROJECT.json --dwelling DWELLING --floor FLOOR --route HANDLE --output NEW.json` 在原住宅结果上附加 `route_topology`。省略 `--route` 时沿用原接口。句柄在已核验的图纸、快照、空间、owner、完整实例路径和调查范围内解析。当前入口继承原生库存的顶层 ModelSpace 范围。输出保留完整原线和原生设备身份。

端点的 LINE、CIRCLE、POINT 及原生多段线有限弧见证，最近原生点、共端、交叉、重合、断口及同设备的其他落点均为图形观测。普通灯与开关在两端时可形成有方向的设计候选。已核验的实际关系各自引用来源文件、文档类型、摘要和 JSON 行指针。内部触点结果按设备、无向端子对及开关状态分别保存。一个端点有多个端子解释时保留冲突。本版查询一条原线，尚未分解线束中每根导线的端子。

### 独立来源和状态

安装管理者通过住宅模块旁的 `reviewed-electrical-records/<scope_digest>.json` 登记完整、独立核验的来源文件。作用域取查询输出的 `scope`，包括项目、平面图及快照、来源空间、图版、建筑、楼层、户位定位和输入清单的字节摘要。文件名使用仓库既有规范 JSON 摘要算法。登记格式为 `{"version":1,"scope":{...},"documents":[{"path":"...","sha256":"..."}]}`。每份来源有完全一致的 `scope`、唯一 `document_id`、`type` 和完整 `rows`。部署者负责核对实际端子表、接线或调试记录以及归档完整性。运行账户的程序、依赖、受控目录及父目录权限沿用部署前验收条件。

|来源 type|每行的对象及依据|
|---|---|
|terminal_schedule|device 完整实例、terminal、function|
|termination|route 完整身份、start/end、device、terminal。须匹配该端的设备及其端子表|
|continuity_record|device、两个不同的已登记 terminals、position、conducting/isolated 的 result|
|control_record|route、controller、load、operation、操作前后 before/response 的 energized/deenergized 状态变化|
|panel_index|panel、唯一的 configuration 身份及跨图 index。configuration 包含系统行身份中除行 handle 之外的全部字段|
|circuit_register|route、panel、完整 system_row、outgoing_terminal|
|material_schedule|route、panel、system_row、field、value、完整区间 [0,1]。按字段检查局部竞争证据，根数保持局部优先|

登记缺失时保留图形、设计候选与缺证原因。已登记来源字节不符时入口拒绝并返回 2。材料字段单列设计比较、来源和对象适用状态。查询不写入生产审批或计量台账。

项目可选的 `electrical_design_context` 包含 `sheet` 和 `symbols` 两个文件引用及 `note_handles`。它读取同快照的原生图例、系统行和说明，仅供应设计解释。有完整明确回路范围、根数区间和管种规格的文字可列为管材候选。可见符号比较保留成员原始顺序、图块基点及几何字段。该上下文没有现场接线证据的准入能力。

对已有可计算的竖向条件路径，查询使用完整精度乘以无冲突的直接根数，并保留两根或多根导线同行的条件。互斥场景单列。合同范围继承原始条款引用，实际路径、材料签发与采购资格独立。

材料表记录支持原生归一化区间。只有覆盖整段的记录才可能使整段字段取得 verified 状态；局部取值不一致时保留两份源记录和区间。导线型号与管种的竞争分别阻断依赖它们的截面、根数或管径。未决和冲突字段的结果值为空，原文保留在证据中。

## Residential Design Budget Calculation V0.1

`run.py --manifest PROJECT --dwelling NAME --floor FLOOR --design-budget VIEW --output book.md`
产生逐段中文计算书。输出后缀 .json 返回同一次计算的结构化视图。原入口及 --route 查询继续可用。

* Contract：VIEW v1 选择已有空间查询的 spatial_project、regions 两个带 path/sha256 的来源，以及 body、window 两个 [id, version]。可选 historical 指向同户位、同调查窗的冻结住宅输出。以项目清单中的原生调查、局部标高、回路行和图纸说明进行连接。研究筛选器不提供线路答案或数量。
* Invariant：按同快照、作用域、父路径、owner、handle 的唯一原生身份列账。材料来源和互斥工况独立保存。先按完整精度计算，再生成六位小数。默认工况为一般楼板、普通完成面、管轴取板中、底边代理及一次转墙。完整导线汇总只包含在该共同工况下可同时采用的段。
* Failure：身份不一致拒绝；不完整边界与未分类对象须可见。竞争板跨、导管敷设方法不匹配、缺少同箱预留依据时保留缺项。禁止以空间位置、箱号或图层推定电气服务归属。
* Acceptance：以独立预算研究的逐段分类、分母、材种、板跨工况和完整精度数值为对照；合成测试覆盖重复引用、冲突来源、缺证、不同施工方法和正式量隔离。公开测试不含工程图或真实对象身份。

VIEW.scope 含 identity、building、floor、dwelling、locator，与同户住宅入口逐字段对应。空间来源沿用独立登记的建筑配准选点；输入文件引用采用 {"path": "...", "sha256": "..."}。历史 pin 的母线集合、逐段数量和小计另与同窗现行重放比对。区域版本按字符串传入，查询示例为 "body": ["主体候选","2"]、"window": ["调查窗","2"]。

表内给出原生段、几何、导线按直接标注与条件推导的小计、三个独立管材方案及合同项目候选。部分配准的可能成员单列，分母无法确定时覆盖率留空；不以窗内母线数冒充整户完整分母。多个局部引下缺少同时成立的证明时仍保留逐段试算，合计留空。已证调查范围外的未配准观察另列。真实工程输入、配准登记和成果仅保存在本地。

### 同户局部引下的条件导线合计

设计视图可用 `wire_combination` 引用带路径和 SHA-256 的组合记录。记录的 `kind` 为 `conditional_wire_combination`，版本为 1。其 `scope` 和 `manifest_sha256` 绑定当前设计视图与项目清单。每个成员登记完整原生线路、开关实例、起止端、局部基准和已选场景 ID。独立的 `evidence` 文件绑定同一清单及户位，各成员以 `selected_scenario` 的文件摘要和字段路径回指含有该线路、设备、端点和场景定义的原始竖向记录。相对路径以引用文件的目录为基准。

入口核对全部已选局部引下。当前支持具有共同标高基准、独立开关、WCS 平面投影范围可分离的原生平直单段。它复用现有空间几何和实际计算出的完整导线行；输入中无需提供段长、根数、小计或覆盖率。重复、遗漏、错绑、相交范围或不支持的路径会拒绝所请求的组合。未请求组合时沿用已有逐段和材料输出。验收包含合法并存、错误范围、场景、端点与重复成员对照。

`summary.wire_combination` 保存本次条件导线组合的来源和成员，`compatible_combination` 仍表示原有跨材料组合同案条件。此输入仅选择可复算的设计假设，无法授予实际施工、配管、采购或正式工程量资格。
