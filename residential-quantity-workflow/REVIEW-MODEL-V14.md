# 住宅条件核量数据与交付 V1.4

## 依据及研究边界

复用 REVIEW-DELIVERY.md、EDITOR-V13.md、review_routes.make、editor_topology.check_native、editor_levels.vertical 及 V1.3 验收《CAD与空间恢复》、复核/allspace.py。E 类项目依据为验收两户四层的图幅、图线、镜像变换、已核独立材料和端高。未取得其他层实测住户。F 类用户要求分开原图、预算与施工管轴。G 类复制楼层与跨层关联始终只供核量预览。无新 CAD 语义，无跨图自动绑定。局部坐标为同图框毫米坐标，图幅比例不重复参与长度换算。原生图元的 Z 不作预算或安装高程。

## Contract

- building_preview.preview(homes, copies=None, links=None) 接受当前重放所得同项目同栋住宅视图。按层、模板、实例、房间、图例设备、箱、回路、逻辑线与材料事件导出 building-preview-v1.4 关联索引。实例 ID 限本层，跨层用楼层、来源户 uid、线路 id 三者定位。copies 提供 source、floor、height_m 和可选 include 来源户 uid 列表。独立楼层变更须提供该层重算视图。links 仅接受 a、b 两端及 source 说明。镜像、复制层仅保留来源参考值，不自动调整竖向。
- review_delivery.export 保留原子发布前的独占暂存边界和已有文件名。review-map-v1.4 的 homes[].model 为版本化只读空间关联，source_paths 保留原始 CAD，budget_paths 按实际材料事件关联原生或编辑路径，按有效端点输出 XYZ，未定位量保留事件，physical_axis 等为空。回投坐标不替代实际接口。重算 power_network.network 作为核图线索。Excel 与核图不新增计量，不把工作簿作为账本，不执行用户提供的公式。
- 上游审核及变更重放仍由 trial_app 负责。展示入口独立复用 _validate 校验当前数据，不导入导出物，不认证审批人，禁止签量。当前只更改应用 Python 导出逻辑，沿用已交付运行时和工作簿格式。

## Invariant

每层先验收台账及重放，再按材料明细以 Decimal 累加一次。镜像、复制、跨层候选不进入原户合计。同一预算事件可以有多管、多个芯号，几何只记一次。主行不以最后一段覆盖分段属性。未知敷设、未绑定材料或标高、无可靠户型坐标变换一律注明或保留空。展示不把原始 CAD 高程、设备插入点或公称管径提升为实测值。

## Failure 及反例矩阵

|入口|破坏项|判定与依据|
|---|---|---|
|preview|重复层、户或引用，伪造正式标记，跨栋、混单位或错误版本|拒绝，不产生预览成果|
|preview|空或未知来源层，未复算的变更、非正层高、同层或反向重复关联|拒绝，跨层关系不能产生长度|
|export|重封材料摘要、改单位、伪造事件或台账、未知端点、冲突几何|重放及关联校验失败，无文件|
|export|缓存回路或覆盖率伪造、未知位置、无高度依据|按当期重算，不能重算则保留待核，不补零|
|export|材料不一致、不同顺序、拆分移动、镜像|主行分段展示，原图与编辑路径、实例和材料保持独立|
|工作簿与核图|公式文本、失效定位、纸张缩放|文本原样，编号定位，窄表单页宽，超宽表多页重复身份|

## Acceptance

运行 tests/test_review_model_v14.py 及原 test_review_delivery、test_v13_followup、test_manual_audit、test_editor_v13。使用合成数据按毫米换算、标高差、镜像和材料数量独立断言。实际两户在隔离副本导出并校验 190 段 380 端点、事件和明细、升降及修改重开。Excel 宿主、住宅全量、Test 15 与冻结清单由终版统一核验。试用审核结果不进入正式工程量或采购。
