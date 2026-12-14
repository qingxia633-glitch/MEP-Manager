# 住宅预算计量口径 V0.1

## 契约

公开入口仍为 run.py --manifest … --dwelling … --floor … --design-budget view.json --output result.json（或 .md）。
不设 measurement_policy 时不访问新登记、不改变原预算和输出格式。
启用时该字段是同安装目录 reviewed-measurements/<SHA-256>.json 的小写十六进制摘要。
沿用 authority_bytes。只有独立审核人可安装登记。部署前检查程序、依赖、登记及来源文件和所有相关父目录不可由查询账户写入、替换或改权。摘要不证明审核人身份。

登记 version=1，kind=budget_measurement，manifest_sha256 固定项目清单，
view_sha256 用 route_intervals.key_of 对去掉 measurement_policy 的原视图计算，绑定户位、楼层、图纸、空间及完整组合凭证。
groups 逐组声明 routes（完整 identity 列表）、anchors（按路线顺序，含 end、device 完整身份和 method）、vertical 和 scenario（原选定场景 ID，无引下为 null）。
仅接受原完整、户内、根数材料路径有效的成员。同组或跨组不得重复。
两段组须另绑定 recovery_id，必须恰为原登记断口两条母线，锚点只选两个外端。
单组内按同一型号、截面、根数、证据等级同行。原组合依据不足时不形成跨组合计。

## 不变量

- native 保持原生端点。lamp_center 用受审 member_path 指定同一灯具可见圆成员，由原生块变换求圆心。
  box_point、mount_point 仅用审核指定的灯盒、开关安装 POINT 成员，须另有独立轮廓接触。
  wall_insert 用贴墙开关插点，另绑定经核准安装侧的原图配准 source（path、sha256）、origin_mm、point_path、vertices_path。
  复读局部点和本线原始 WCS 顶点，两者必须匹配。没有证据的设备使用 native，不能猜中心或加固定半径。
- 替换端点只作用于端部直段，保留有序中间点、有限弧和绕行，端弧不重拟合。
  仅已验证同轴单跨成对断口按两个外参照之间计一次，保留原段与恢复分量，禁止再补长。
  转换后两开端在原断口和参照连线方向都须保持严格顺序。两端均为 native 时直接保留原两段加恢复值。
  新路径重新检查主体空间。任何参照都不代表物理接线端子。
- design 沿用原有条件竖向。slab_top 仅对已有合格单次引下，用局部上板顶减本层完成面和开关底边高度。
  不另扣地坪，不产生实际轴位，不解除支承、构造或根数竞争。
- 新层只作计长比较。内部保留未舍入值，另列水平每组先取整毫米（半进）后乘根数的对照。
  报表展示六位，合同舍入未指定。合同、正式工程量、采购、原有统计分母及资格不变。

## 失败与验收

定向反例见 tests/test_measurement.py。错登记、错图纸或端点、缺证或跨区、重复对象、丢失恢复、冲突、退化和不支持的转换均拒绝，不静默回退。
验收包含非共线中心、贴墙复核、单独参照、不同高程、保留内部折点与弧长、断口只计一次和未启用历史字节对照。
不触达生产 Builder、独立授权或任何签发接口。

## 对照与计量边界

示例组形如 `{"routes":[I],"anchors":[{"end":"start","device":D,"method":"lamp_center","member_path":M},{"end":"end","device":S,"method":"native"}],"vertical":"design","scenario":V}`。
I、D、S 为原预算对应完整身份，M 为从实例到圆成员的句柄数组，V 为 vertical_choice 原值。登记不接收人工量取长度。
measurement.groups 中 original_wire_m 包含原预算固有恢复，wire_m 是另一口径，二者不能相加。
budget_intervals 仅为转换后预算线的分段参数，沿用 partition 的字段名，不是新增 CAD 见证。纯原生时为 null，空间证据沿用原行及恢复区间。
新层不计箱端预留、灯尾线或合同量。涉及合同计量时仍须分文件、工作表、条款位置、版本和适用对象核对，不能用同号条款代替。
