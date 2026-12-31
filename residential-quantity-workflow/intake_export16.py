"""Render only the server's rechecked floor. See INTAKE-FLOOR.md."""
from html import escape
import json
from intake_workspace import offline


def export(stage,result):
    from openpyxl import Workbook
    from openpyxl.utils import get_column_letter
    wb=Workbook()
    wb.remove(wb.active)
    def sheet(title,heads):
        ws=wb.create_sheet(title)
        ws.append(heads)
        ws.freeze_panes='C2'
        for i in range(len(heads)):
            ws.column_dimensions[get_column_letter(i+1)].width=24
        return ws
    def append(ws,row):
        ws.append(row)
        for cell in ws[ws.max_row]:
            if isinstance(cell.value,str):
                cell.data_type='s'
    summary=sheet('已核分量',['材料','单位','原户当前条件量','逐行复核','原精度米'])
    detail=sheet('材料',['住户','类别','图幅','箱','回路','图线','设备','分量','芯','材料','单位','状态',
                         '数量','原精度米','有效分量','事件','排重身份','户实例'])
    figures=sheet('图示设备',['住户','类别','图幅','原始路径','图示件','代号','图例','本次勾选','户实例'])
    rules=sheet('业务核对',['住户','核对人','范围','回路','设备','依据','核对结果'])
    space=sheet('空间路径',['住户','图幅','事件','原线','原图毫米','预算毫米','投影毫米','起高米','止高米','修改','区间米','接续','分点毫米'])
    states=dict(held='暂缓',excluded='排除',incomplete='关联待核',suggested='未核',confirmed='已选')
    kinds=dict(horizontal='实画',gap='交叉留白',vertical='竖向',allowance='预算预留')
    homes={h['instance']:h for h in result['homes']}
    caption='整层原户已核分量 · 含已选预算修改，镜像只作参考，不能另加原账或作为整层完成量'
    summary.column_dimensions['A'].width=42
    pages=['<meta charset=utf-8><title>整层核图</title><style>body{font:15px system-ui;background:#0c1a28;color:#d7ecec;padding:2vw}a{color:#4cd4bc}table{border-collapse:collapse}td{border:1px solid #486373;padding:6px}tr:target{background:#166651}</style>',
           '<h1>'+caption+'</h1>',escape(str(result['counted'])),'<p>'+escape('；'.join(result['issues']))+'</p>']
    units={}
    for m in result['materials']:
        h=homes[m['instance']]
        active=m['status']=='confirmed' and not m['mirror']
        if active:
            units[m['spec']]=m['unit']
        append(detail,[h['group']['name'],'镜像' if m['mirror'] else '修改演练' if m['scenario'] else '原户',
            m['sheet'],m['panel'],m['circuit'],m['edge'],m['device'],kinds[m['kind']],m['core'] or '管',
            m['spec'],m['unit'],states[m['status']],float(m['quantity']),m['quantity'],int(active),
            m['event'],m['source_event'],m['instance']])
    for n,(spec,v) in enumerate(result['counted'].items(),2):
        append(summary,[spec,units[spec],float(v),None,v])
        summary.cell(n,4,f'=SUMIFS(材料!M:M,材料!J:J,A{n},材料!O:O,1)')
    summary.append([caption])
    for j,h in enumerate(homes.values()):
        name=h['group']['name']
        reviewer=h['choice']['reviewer']
        desk=h['workbench']
        pages.append('<h2>'+escape(name)+'</h2>'+escape(str(h['counted'])))
        mapped=[dict(p,budget_mm=p['view_mm']) for p in desk['budget_paths']]
        pages.append(offline(dict(budget_paths=mapped)).replace('href="#e',f'href="#h{j}e'))
        pages.append('<table><tr><th>编号</th><th>图幅</th><th>回路</th><th>原线</th><th>分量</th><th>状态</th><th>米</th><th>管</th><th>线及芯号</th></tr>')
        for i,(p,e) in enumerate(zip(desk['budget_paths'],h['events'],strict=True),1):
            append(space,[name,p['sheet'],p['event'],p['edge'],str(p['raw_mm']),str(p['budget_mm']),
                          str(p['view_mm']),p['from_m'],p['to_m'],str(p['edits']),str(p['intervals']),str(p['connection']),str(p.get('cut_mm'))])
            values=[i,p['sheet'],p['circuit'],p['edge'],kinds[p['kind']],states[p['status']],p['m'],
                    p['pipe'] or '不计管',p['wire']+' · '+','.join(e['wire_m'])]
            pages.append(f'<tr id="h{j}e{i}">'+''.join('<td>'+escape(str(v))+'</td>' for v in values)+'</tr>')
        pages.append('</table><p>'+escape('；'.join(h['issues']))+'</p>')
        for x in h['figures']:
            append(figures,[name,'镜像' if h['mirror'] else '原户',x['sheet'],'/'.join(x['native']),
                            x['category'],x['model'],' / '.join(x['legends']),x['amount'],h['instance']])
        for r in desk['rules']:
            append(rules,[name,reviewer,r['level'],r.get('circuit'),r.get('device'),h['labels'][r['name']],
                          '已选' if r['selected'] else '待核'])
        for edit in h['choice']['edits']+h['choice'].get('sections',[]):
            append(rules,[name,reviewer,'预算修改',None,edit.get('id') or edit.get('event'),edit['reason'],str(edit)])
    for ws in wb:
        ws.auto_filter.ref=ws.dimensions
    wb.save(stage/'整层核量.xlsx')
    (stage/'整层核图.html').write_text(''.join(pages),'utf8')
    (stage/'整层调查及空间依据.json').write_text(json.dumps(result,ensure_ascii=False,default=str,allow_nan=False),'utf8')
