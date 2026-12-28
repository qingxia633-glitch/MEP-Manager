/**
 * Contract v1: one new CLI report and an existing output directory -> two review workbooks.
 * Invariant: one row per (event, spec, core); totals by spec only, never sum across units.
 * Failure: reject malformed, duplicate, candidate quantities or inconsistent totals before export.
 * Acceptance: compare saved formulas with independent decimals; exercise blank/zero/manual inputs.
 * This presentation layer neither authenticates a report nor grants engineering eligibility.
 */
import fs from 'node:fs/promises';
import path from 'node:path';
import { SpreadsheetFile, Workbook } from '@oai/artifact-tool';

const kinds = ['水平', '竖向', '预留', '短接'];
const units = ['管米', '单线米'];
const amount = '#,##0.000000';
const names = ['强电计算书.xlsx', '人工对量模板.xlsx'];

function requireField(ok, reason) {
  if (!ok) throw new Error(reason);
}

function record(row, keys, mandatory = []) {
  requireField(row && typeof row === 'object' && !Array.isArray(row), '记录格式错误');
  for (const key of keys.split(' ')) {
    const v = row[key];
    requireField(v === null || Number.isFinite(v) ||
      (typeof v === 'string' && v.length < 32767 && !/[\x00-\x08\x0b\x0c\x0e-\x1f]/.test(v)), '字段错误 ' + key);
    if (mandatory.includes(key)) requireField(v != null && String(v).trim(), '字段缺失 ' + key);
  }
}

function validate(r) {
  record(r, 'title state', ['title']);
  const identity = 'project building floor layout dwelling revision';
  record(r.scope, identity, identity.split(' '));
  requireField(['候选待核', '隔离条件分量'].includes(r.state), '计算状态错误');
  requireField([r.materials, r.devices, r.circuits, r.questions].every(Array.isArray) &&
    r.totals && typeof r.totals === 'object' && !Array.isArray(r.totals), '清册不全');
  const reviewed = r.state === '隔离条件分量';
  const ids = new Set();
  for (const d of r.devices) {
    record(d, 'id category model room height area sheet quantity status', ['id', 'sheet', 'status']);
    const id = String(d.id).trim().toUpperCase();
    requireField(!ids.has(id) && (d.quantity === null || (reviewed && d.quantity === 1)), '设备重复或计数错误');
    ids.add(id);
  }
  for (const c of r.circuits)
    record(c, 'panel code purpose breaker pipe wire method sheet edges status', ['sheet', 'status']);
  for (const q of r.questions) record(q, 'code object issue effect', ['code', 'issue']);

  // Compare report decimals exactly before converting to Excel's numeric representation.
  const lengths = [...r.materials.map(x => x.m), ...Object.values(r.totals)];
  let places = 0;
  for (const x of lengths) {
    requireField(typeof x === 'string' && /^\d+(\.\d+)?$/.test(x) && x.length < 32767 &&
      Number.isFinite(+x) && +x > 0, '分量必须为正十进制米数');
    places = Math.max(places, x.split('.')[1]?.length ?? 0);
  }
  const exact = x => {
    const [whole, frac = ''] = x.split('.');
    return BigInt(whole + frac.padEnd(places, '0'));
  };
  const events = new Set();
  const groups = new Map();
  for (const m of r.materials) {
    record(m, 'event circuit edge device room kind spec core unit m sheet rule', ['event','spec','sheet','rule']);
    const core = String(m.core ?? '').trim().toUpperCase();
    requireField(reviewed && kinds.includes(m.kind) && units.includes(m.unit) &&
      (m.unit === '单线米') === Boolean(core), '状态、分项、单位或芯号错误');
    requireField(typeof m.spec === 'string' && m.spec === m.spec.trim() && !/^[<>=]|[~?*]/.test(m.spec), '规格不适用于精确匹配');
    const key = JSON.stringify([String(m.event).trim().toUpperCase(), m.spec, core]);
    requireField(!events.has(key), '材料事件重复');
    events.add(key);
    const g = groups.get(m.spec) ?? {unit: m.unit, sum: 0n};
    requireField(g.unit === m.unit, '同规格计量单位冲突');
    g.sum += exact(m.m);
    groups.set(m.spec, g);
  }
  requireField(groups.size === Object.keys(r.totals).length &&
    new Set([...groups.keys()].map(k => k.toUpperCase())).size === groups.size, '汇总规格冲突');
  for (const [spec, g] of groups)
    requireField(Object.hasOwn(r.totals, spec) && exact(r.totals[spec]) === g.sum, '材料总分不符');
  return [...groups].map(([spec, g]) => [spec, g.unit]);
}

function literal(v) {
  return typeof v === 'string' && v.startsWith('=') ? "'" + v : v;
}

const [src, dir] = process.argv.slice(2);
requireField(process.argv.length === 4 && (await fs.stat(dir)).isDirectory(), '需要本次报告及现有输出目录');
const report = JSON.parse(await fs.readFile(src, 'utf8'));
const specs = validate(report);
const { scope, state, materials, devices, circuits, questions } = report;
const { project, building, floor, layout, dwelling, revision } = scope;
const font = {name: 'Helvetica Neue', size: 10, color: '#203952'};
const teal = '#0D6669';
const col = i => String.fromCharCode(66 + i);
const end = n => 9 + n;

function sheet(book, name, table, note, headers, widths, rows) {
  const s = book.worksheets.add(name);
  s.showGridLines = false;
  const last = col(headers.length - 1);
  const range = a => s.getRange(a);
  range('A1').format.columnWidth = 2;
  const body = range('B2:' + last + end(rows.length));
  body.format.font = font;
  body.format.verticalAlignment = 'center';
  widths.forEach((w, i) => range(col(i) + '2').format.columnWidth = w);
  range('B2:B7').values = [[literal(report.title + '  ' + (book === main ? '强电计算书' : '人工对量模板'))],
    [name], [null], [literal(project + '    楼栋 ' + building + '    楼层 ' + floor + '    户型 ' + layout + '    住户 ' + dwelling)],
    ['展示副本，单表未核验 · ' + state + '    ' + note], ['版本 ' + revision]];
  range('B2').format.font = {...font, bold:true, size:14};
  range('B2').format.rowHeight = 28;
  range('B2:' + last + '2').format.borders = {bottom:{style:'thin',color:'#91BCBE'}};
  range('B3').format.font = {...font,bold:true,color:teal};
  range('B5:B7').format.rowHeight = 20;
  range('B6').format.font = {...font,bold:true,color:'#84470D'};
  range('B7').format.font = {...font,italic:true,color:'#536B7E'};
  range('A8').format.rowHeight = 6;
  range('A9').values = [['x']];
  range('A9').format.font = {...font,color:'#CDD8DF'};
  const h = range('B9:' + last + '9');
  h.values = [headers];
  if (rows.length) {
    const data = range('B10:' + last + end(rows.length));
    data.values = rows.map(row => row.map(literal));
    data.format.wrapText = true;
    data.format.horizontalAlignment = 'left';
    const t = s.tables.add('B9:' + last + end(rows.length), true, table);
    t.style = 'TableStyleLight1';
    t.showFilterButton = true;
    rows.forEach((row,i) => {
      const lines = row.map((v,j) => Math.ceil(String(v ?? '').replace(/[^\x00-\x7F]/g,'aa').length / (widths[j] - 3)));
      range('B' + (i + 10)).format.rowHeight = Math.min(400, 5 + 16 * Math.max(1, ...lines));
    });
    if (rows.length > 12) s.freezePanes.freezeRows(9);
  } else {
    range('B10').values = [['本次没有可列明的记录']];
    range('B10').format.rowHeight = 22;
  }
  h.format = {fill:teal,font:{...font,bold:true,color:'#FFFFFF'},horizontalAlignment:'center',
    verticalAlignment:'center',rowHeight:25,borders:{insideVertical:{style:'thin',color:'#FFFFFF'}}};
  return s;
}

function numeric(s, a, fmt = amount) {
  const r = s.getRange(a);
  r.setNumberFormat(fmt);
  r.format.wrapText = false;
  r.format.horizontalAlignment = 'right';
}

function formulas(s, letters, rows, fn) {
  if (!rows.length) return;
  const address = letters[0] + '10:' + letters.at(-1) + end(rows.length);
  s.getRange(address).formulas = rows.map((_,i) => fn(i + 10));
}

function compare(s, rows, columns, count = false) {
  if (!rows.length) return;
  const [base, entry, diff, status, note] = columns;
  const cells = c => c + '10:' + c + end(rows.length);
  numeric(s,base + '10:' + diff + end(rows.length), count ? '0' : amount);
  for (const k of [entry,note]) {
    const r = s.getRange(cells(k));
    r.format.fill = '#FFF2CF';
    r.format.font = {...font,color:'#164880'};
  }
  s.dataValidations.add({range:cells(entry),rule:{type:count?'whole':'decimal',operator:'greaterThanOrEqual',formula1:0}});
  formulas(s,diff + status,rows,i => {
    const b = base + i, e = entry + i, d = diff + i;
    const whole = count ? ',INT(' + e + ')=' + e : '';
    return [
      `=IF(COUNT(${b}:${e})=2,IF(AND(${e}>=0${whole}),${e}-${b},""),"")`,
      `=IF(ISBLANK(${e}),"待录入",IF(COUNT(${d})=0,"检查录入",IF(ROUND(${d},6)=0,"一致","有差异")))`,
    ];
  });
  s.getRange(cells(status)).conditionalFormats.addCustom(`OR(${status}10="检查录入",${status}10="有差异")`,
    {fill:'#FCE4DE',font:{color:'#9D301B',bold:true}});
}

const main = Workbook.create();
const totals = sheet(main,'规格汇总','MaterialTotals','仅含本次独立分量。空白分项未列入，预留为预算值。不得作为整户或采购量。',
  ['材料规格','单位',...kinds,'分量合计','明细行数'],[23,14,17,17,17,17,18,15],
  specs.map(x => [...x,null,null,null,null,null,null]));
const detail = sheet(main,'材料明细','MaterialLines','一行对应一项管段或一根线芯。按事件、区段和图纸查找计算依据。',
  ['事件编号','回路','区段图元','设备','房间','材料','规格','芯号','单位','分项','程序量','计算状态','来源图纸','工程规则','楼栋','楼层','户型','住户'],
  [25,13,22,20,16,12,20,12,14,12,17,20,34,42,16,16,16,18],
  materials.map(m => [m.event,m.circuit,m.edge,m.device,m.room,m.unit==='管米'?'导管':'导线',m.spec,m.core,m.unit,m.kind,+m.m,null,m.sheet,m.rule,building,floor,layout,dwelling]));
sheet(main,'回路矩阵','CircuitRows','系统行仅说明设计要求。各区段的计量依据见材料明细。',
  ['配电箱','回路','用途','断路器','导管','导线','敷设方式','来源图纸','候选区段','状态'],
  [19,14,22,22,18,28,20,35,48,28],circuits.map(c => [c.panel,c.code,c.purpose,c.breaker,c.pipe,c.wire,c.method,c.sheet,c.edges,c.status]));
const inventory = sheet(main,'设备清册','DeviceList','仅列有依据的独立单件数。空白表示未计，不能据此推算暗盒。',
  ['设备图元','类别','型号','房间','安装高度','区域','来源图纸','分量（件）','状态'],
  [23,24,20,17,20,21,33,17,34],devices.map(d => [d.id,d.category,d.model,d.room,d.height,d.area,d.sheet,d.quantity,d.status]));
if (devices.length) numeric(inventory,'I10:I'+end(devices.length),'0');
sheet(main,'待核事项','OpenQuestions','按定位对象回查图元或回路，确认依据后再复算。',
  ['问题编号','定位对象','待核原因','计量影响'],[24,35,54,48],questions.map(q => [q.code,q.object,q.issue,q.effect]));

if (report.equipment) {
  sheet(main,'定位复核','Locations','定位与平面别名共用同一条记录。空白待核，计件不推算实装或底盒。',
    ['定位','图号','型号','类别','区域','图符','图示件','条件件','新增条件件','面板','底盒','接线盒','实装','待核','依据','处置'],
    [20,18,18,25,13,11,11,11,14,12,12,12,12,12,34,40], report.equipment.map(d =>
    [d.id,d.sheet,d.model,d.category,d.area,d.symbols,d.diagram,d.conditional,d.extra,d.panel,d.box,d.junction,
      d.installed,d.pending,d.legend,d.decision]));
  const changes = report.changes;
  sheet(main,'审核变更','Revisions','按本次独立裁定列示。无变化时不虚构差量。',
    ['版本','材料','原隔离量','本次增量','本次隔离量'],[34,20,26,26,26],
    Object.entries(report.totals).map(([k,v])=>[report.revision,k,changes?.before[k] ?? v,changes?.added[k] ?? null,v]));
}

const manual = Workbook.create();
const hint = '录入对方量及依据。差量为对方量减程序量。';
const bySpec = sheet(manual,'规格对量','CompareSpecs',hint+'按规格与逐条对量分别录入。',
  ['材料规格','单位','程序量','对方量','差量','核对状态','对方依据或备注'],[24,14,18,18,18,17,42],specs.map(x=>[...x,null,null,null,null,null]));
const byEvent = sheet(manual,'逐条对量','CompareLines',hint+'管段和线芯分别核对。',
  ['事件编号','规格','芯号','单位','程序量','对方量','差量','核对状态','对方依据或备注','回路','区段图元','分项'],
  [25,19,12,14,18,18,18,17,36,13,22,13],materials.map(m=>[m.event,m.spec,m.core,m.unit,+m.m,null,null,null,null,m.circuit,m.edge,m.kind]));
const pieces = devices.filter(d => d.quantity === 1);
const byDevice = sheet(manual,'设备对量','CompareDevices','仅对照有条件计数的独立设备。填入非负整数件数，差量为对方量减程序量。',
  ['设备图元','类别','程序量（件）','对方量（件）','差量（件）','核对状态','对方依据或备注','来源图纸'],
  [22,22,19,19,18,17,35,30],pieces.map(d=>[d.id,d.category,d.quantity,null,null,null,null,d.sheet]));

if (materials.length) {
  const ref = (s,c) => `'${s.name}'!$${c}$10:$${c}$${end(materials.length)}`;
  const spec = ref(detail,'H'), kind = ref(detail,'K'), value = ref(detail,'L');
  numeric(detail,'L10:L'+end(materials.length));
  formulas(detail,'M',materials,i=>[`=IF(AND(COUNT(L${i})=1,L${i}>0),"隔离条件分量","检查分量")`]);
  numeric(totals,'D10:H'+end(specs.length));
  numeric(totals,'I10:I'+end(specs.length),'0');
  formulas(totals,'DEFGHI',specs,i=>[
    ...[...'DEFG'].map(c=>{
      const filter = `${spec},$B${i},${kind},${c}$9`;
      return `=IF(COUNTIFS(${filter})=0,"",IF(COUNTIFS(${filter},${ref(detail,'M')},"检查分量")>0,"待核",SUMIFS(${value},${filter})))`;
    }),
    `=IF(COUNTIF(D${i}:G${i},"待核")>0,"待核",SUM(D${i}:G${i}))`, `=COUNTIF(${spec},$B${i})`
  ]);
  totals.getRange('H10:H'+end(specs.length)).format.font = {...font,bold:true,color:teal};
  const key = ref(byEvent,'C'), n = ref(byEvent,'F');
  formulas(bySpec,'D',specs,i=>[`=IF(COUNTIFS(${key},B${i},${n},">0")=COUNTIF(${key},B${i}),SUMIFS(${n},${key},B${i}),"待核")`]);
}
compare(bySpec,specs,'DEFGH');
compare(byEvent,materials,'FGHIJ');
compare(byDevice,pieces,'DEFGH',true);

const existing = await fs.readdir(dir);
requireField(!names.some(name=>existing.includes(name)), '导出文件已存在');
const pending = [];
for (const book of [main, manual]) {
  book.recalculate();
  pending.push(await SpreadsheetFile.exportXlsx(book));
}
for (let i=0;i<names.length;i++) {
  const output = path.join(dir,names[i]);
  const reserved = await fs.open(output,'wx');
  await reserved.close();
  await pending[i].save(output);
}
