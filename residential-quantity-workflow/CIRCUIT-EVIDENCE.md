# 新项目图示补充 1.5.1

## 研究依据
复用 CIRCUIT-TAKEOFF、WIZARD-V4、LAYING-APPLICABILITY、BRANCH-SEGMENT-LAYING 和 socket_events 的墙盒规则。B 类原生对象为已有 ModelSpace INSERT、嵌套块样例、实体轮廓接触、带原始顶点和凸度的 LWPOLYLINE。附加图例几何只比较定义，不将带弧样例折直计长。E 类已核对同一标准层定位、照明、动力及系统行。同一模板隐藏名可以对应多种可见用途。分户绕墙分组属 G 类，直接户箱图示可补充接近分界的灯具。设备自身、安装、配件和供电判断分离。

外部仅作 E 类异项目表达样本。广东省城乡规划设计研究院[点位表](https://gjj.gz.gov.cn/attachment/7/7289/7289410/8960281.pdf#page=16)区分位数、床头柜、普通与专用。[荔湾公开施工说明](https://www.lw.gov.cn/attachment/7/7191/7191956/8640094.pdf#page=30)有单相二、三极暗插座及 FC/CC/WC。[上海公开设计说明](https://zjw.sh.gov.cn/zt2018/pdf/0806.pdf#page=47)有组合插座及防溅限定。不能据此推定本项目工程规则、数量、是否适用或物理接口。未取得新的 A 类批准依据。历史参数仅用于独立场景。

## Contract
circuit_takeoff.investigate 重读六源，circuit_patterns 规范化候选，circuit_supplement 匹配补充证据。保持 residential-circuit/1，增加图示候选与 proof，保持条件试算。replay_jumper 只接收独立锁定的历史项目参数，重建原图候选后另出情景值，不写入调查结果、旧项目、采购或工程量。

## Invariant / Failure
所有新增事件必须要求本户系统依据。沿地和沿顶均按图示底边，沿顶另核上层板，混合或缺失不猜分段。异名、异电压、极数矛盾、专用混同不得带入普通支路。图例竞争不赋予审批。短接无实画不以插点距补，重放缺摘要、异图、异户、同墙竞争拒绝。厨房扩展须核原始链、唯一单横穿、无其他引线、末端双视图及独立决定。其桥接部分不入账。

## Acceptance
tests/test_circuit_evidence.py 测直接分类竞争、同义、标高方向、单位、缺证、跨户、重放及几何重复。真实独立重编对照、逐芯复算及总回归另行记录。未签发 Builder 计划，既有冻结对象、旧试算和基准保持。
