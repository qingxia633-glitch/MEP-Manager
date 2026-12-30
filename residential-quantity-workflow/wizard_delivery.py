"""Offline intake exports. Rebuild the selected run before publishing; see WIZARD.md."""
from collections import defaultdict
from decimal import Decimal, localcontext
from html import escape
import json
import re
from xml.etree import ElementTree
from zipfile import ZipFile, ZIP_DEFLATED

from delivery_integrity import publish, seal
from socket_budget import key_of, require

XML='http://schemas.openxmlformats.org/spreadsheetml/2006/main'
REL='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PKG='http://schemas.openxmlformats.org/package/2006/relationships'
TYPE='application/vnd.openxmlformats-officedocument.spreadsheetml.'
HTML='核图计算书.html'


def _text(v):
    return escape(re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', ' ',str(v)))


def _sheets(r):
    totals=defaultdict(Decimal)
    groups=defaultdict(list)
    with localcontext() as c:
        c.prec=80
        for e in r['ledger']:
            key=e['spec'],e['unit']
            totals[key]+=Decimal(e['quantity'])
            groups[key].append(e)
    rows=[['材料或图示件','单位','条件量','原精度','回路','来源图号','核图编号','算式']]
    links={}
    grouped=[]
    for (spec,unit),items in groups.items():
        v=totals[spec,unit]
        rows.append([spec,unit,v,str(v),'小计','','',f'{len(items)} 项 · 展开核对'])
        for e in items:
            idx=len(rows)+1
            links[idx]=e['object']
            grouped.append(idx)
            rows.append([spec,unit,Decimal(e['quantity']),e['quantity'],e['circuit'] or '图示件',
                         e['sheet'],e['object'],e['formula']])
    if not groups:
        rows.append(['无可计分量，详见待核','','','','','','',''])
    cover=[['本户范围','记录'],['状态','条件分量，未签发' if groups else '仅调查，无可计分量'],
           ['楼栋',r['selection']['building']],['楼层',r['selection']['floor']],['户型',r['selection']['layout']],
           ['审核人',r['review']['reviewer'] or '未人工审核'],['批次',r['review']['token']],
           ['适用范围','图示件与获核原线的水平净段，排除竖向、留白、预留、共管及完整回路'],
           ['用法','展开材料明细，点击核图编号跳转同目录核图计算书。无法跳转时按编号查找。']]
    if r.get('space') and r['space']['views']['定位'].get('extent_only'):
        cover.append(['局部核对','仅按人工核对的独立图示件计数，显示框为图符范围，户界待核。'])
        f=r['project']['evidence'].get('feed')
        if f:
            cover.extend([['户箱引线',f['row']['panel']+' · '+f['row']['sheet']+' · '+' '.join(v['text'] for v in f['row']['cells'])],
                          ['扩展属性',' / '.join(f['background'].get('1000',[]))],
                          ['试算选择','本次依系统图按独立一管、明示根数试算，实际供电未核'
                           if r['review']['answers'].get('schedule')=='schedule' else '暂缓计量']])
    sources=[['原件','类型','字节数','原件 SHA-256']]
    sources.extend([[f['name'],f['kind'],f['bytes'],f['sha256']] for f in r['files']])
    issues=[['状态','说明']]
    for k,label in [('issues','缺项'),('pending','待核'),('omit','单独暂缓')]:
        issues.extend([[label,v] for v in r[k]])
    issues.append(['未核','不作施工位置、完整回路、采购或正式工程量依据'])
    details=[['图示或系统','对象','说明']]
    details.extend([[v['title'],v['object'],v['detail']] for v in r['display']])
    return [('使用说明',cover,[22,95],{},[]),('材料明细',rows,[42,13,16,24,18,19,68,50],links,grouped),
            ('调查清册',details,[32,22,90],{},[]),('待核',issues,[18,100],{},[]),
            ('原件',sources,[42,14,16,70],{},[])]


def _relationships(rows):
    parts=''.join(f'<Relationship Id="rId{i}" Target="{target}" Type="{REL}/{kind}" {extra}/>'
                  for i,(kind,target,extra) in enumerate(rows,1))
    return f'<Relationships xmlns="{PKG}">{parts}</Relationships>'


def _workbook(path,sheets):
    with ZipFile(path,'x',ZIP_DEFLATED) as z:
        names=[]
        rels=[]
        types=['<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
               f'<Override PartName="/xl/workbook.xml" ContentType="{TYPE}sheet.main+xml"/>',
               f'<Override PartName="/xl/styles.xml" ContentType="{TYPE}styles+xml"/>']
        for i,(title,rows,widths,links,grouped) in enumerate(sheets,1):
            name=f'worksheets/sheet{i}.xml'
            names.append(f'<sheet name="{title}" sheetId="{i}" r:id="rId{i}"/>')
            rels.append(('worksheet',name,''))
            types.append(f'<Override PartName="/xl/{name}" ContentType="{TYPE}worksheet+xml"/>')
            data=[f'<worksheet xmlns="{XML}" xmlns:r="{REL}">',
                  '<sheetPr><outlinePr summaryBelow="0"/></sheetPr><sheetViews><sheetView workbookViewId="0">'
                  '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
                  '</sheetView></sheetViews><cols>']
            for j,width in enumerate(widths,1):
                data.append(f'<col min="{j}" max="{j}" width="{width}" customWidth="1"/>')
            data.append('</cols><sheetData>')
            for n,row in enumerate(rows,1):
                outline='outlineLevel="1"' if n in grouped else ''
                data.append(f'<row r="{n}" {outline}>')
                for j,val in enumerate(row):
                    cell=chr(65+j)+str(n)
                    style=1 if n==1 else 2 if n in links and j==6 else 0
                    if type(val) in (int,Decimal):
                        data.append(f'<c r="{cell}"><v>{val}</v></c>')
                    else:
                        text=_text(val)
                        require(len(text)<32767,'单格文字过长，请先缩小范围')
                        data.append(f'<c r="{cell}" s="{style}" t="inlineStr"><is><t>{text}</t></is></c>')
                data.append('</row>')
            data.append('</sheetData>')
            if links:
                data.append('<hyperlinks>')
                for n,ref in links.items():
                    data.append(f'<hyperlink ref="G{n}" r:id="rId1" location="ref-{ref}"/>')
                data.append('</hyperlinks>')
                z.writestr(f'xl/worksheets/_rels/sheet{i}.xml.rels',
                           _relationships([('hyperlink',HTML,'TargetMode="External"')]))
            data.append('<pageSetup orientation="landscape" paperSize="9"/></worksheet>')
            z.writestr('xl/'+name,''.join(data))
        z.writestr('_rels/.rels',_relationships([('officeDocument','xl/workbook.xml','')]))
        z.writestr('xl/workbook.xml',f'<workbook xmlns="{XML}" xmlns:r="{REL}"><sheets>'+
                   ''.join(names)+'</sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels',_relationships(rels+[('styles','styles.xml','')]))
        z.writestr('xl/styles.xml',f'<styleSheet xmlns="{XML}">'+
            '<fonts count="3"><font><sz val="11"/></font><font><b/><color rgb="FFFFFFFF"/></font>'
            '<font><u/><color rgb="FF006B9B"/></font></fonts>'
            '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
            '<fill><patternFill patternType="solid"><fgColor rgb="FF155B62"/><bgColor indexed="64"/></patternFill></fill></fills>'
            '<borders count="1"><border/></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
            '<cellXfs count="3">'+''.join(f'<xf numFmtId="0" fontId="{j}" fillId="{2 if j==1 else 0}" borderId="0" '
            'xfId="0" applyAlignment="1" applyFont="1" applyFill="1"><alignment wrapText="1" vertical="center"/></xf>'
            for j in range(3))+'</cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')
        z.writestr('[Content_Types].xml','<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'+
                   ''.join(types)+'</Types>')
    with ZipFile(path) as z:
        for filename in z.namelist():
            ElementTree.fromstring(z.read(filename))


def _graphic(r):
    if not r['space']:
        return ''
    poly=r['space']['views']['定位']['polygon']
    x,y=zip(*poly)
    w,h=max(x)-min(x),max(y)-min(y)
    margin=max(w,h)*.08
    def pts(points):
        return ' '.join(f'{x},{-y}' for x,y in points)
    shapes=[f'<svg viewBox="{min(x)-margin} {-max(y)-margin} {w+2*margin} {h+2*margin}">',
            f'<polygon fill="#eef4fa" stroke="#888" points="{pts(poly)}" stroke-width="15"/>']
    for obj in r['lines']+r['devices']:
        kind='line' if 'world' in obj else 'device'
        xy=obj['local']
        ref=obj['native_reference']
        key=next((e['object'] for e in r['ledger'] if e['native_reference']==ref),None)
        color='#15726e' if key else '#ba5419'
        label=_text((obj.get('model') or obj.get('circuit') or '待核')+' · '+ref[-1])
        if key:
            shapes.append(f'<a href="#ref-{key}">')
        if kind=='line':
            shapes.append(f'<polyline points="{pts(xy)}" stroke="{color}" stroke-width="42" fill="none"><title>{label}</title></polyline>')
        else:
            shapes.append(f'<circle cx="{xy[0]}" cy="{-xy[1]}" r="110" fill="{color}"><title>{label}</title></circle>')
            shapes.append(f'<text x="{xy[0]+130}" y="{-xy[1]-90}" font-size="150">{label}</text>')
        if key:
            shapes.append('</a>')
    return ''.join(shapes)+'</svg>'


def _page(r,sheets):
    html=['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>本户离线核图</title>',
          '<style>body{font:15px/1.7 "Microsoft YaHei",sans-serif;max-width:1200px;margin:auto;padding:2em;color:#16424f}'
          'svg{width:100%;max-height:65vh}table{border-collapse:collapse;width:100%;overflow-wrap:anywhere;table-layout:fixed}'
          'td,th{border:1px solid #c1d6db;padding:8px}th{background:#16424f;color:white}:target{background:#ffe599}</style>',
          '<h1>本户离线核图 · 条件分量</h1><p>图符投影仅供核对，局部调查的显示范围不代表户界。绿色已计，橙色待核。点击图元查阅材料。</p>',
          _graphic(r)]
    anchors=set()
    for title,rows,_,links,_ in sheets:
        html.append('<h2>'+title+'</h2><table>')
        for i,row in enumerate(rows,1):
            ident=''
            if i in links and links[i] not in anchors:
                ident=f' id="ref-{links[i]}"'
                anchors.add(links[i])
            tag='th' if i==1 else 'td'
            html.append('<tr'+ident+'>'+''.join(f'<{tag}>{_text(v)}</{tag}>' for v in row)+'</tr>')
        html.append('</table>')
    return ''.join(html)+'</html>'


def deliver(out,root,spec,run,stable):
    from trial_app import checked,read_survey
    from wizard_intake import VERSION,_build
    require(checked(root)==spec and not spec['ready'],'导出输入已变化')
    saved=read_survey(run,spec)
    require(saved['version']==VERSION,'需先重新调查')
    rev=saved['review']
    r=_build(root,spec,dict(token=rev['token'],answers=rev['answers'],reviewer=rev['reviewer'] or '',
                            omit=saved['omit'],policy=saved.get('policy')))
    require(key_of(saved)==key_of(r),'交付重放不一致')
    stable()
    with publish(out) as stage:
        receipt=_write(stage,r)
        require(checked(root)==spec and key_of(read_survey(run,spec))==key_of(r),'来源或调查已变化')
        stable()
    return receipt


def _write(stage,r):
    sheets=_sheets(r)
    _workbook(stage/'强电计算书.xlsx',sheets)
    (stage/HTML).write_text(_page(r,sheets),encoding='utf8')
    names={'强电计算书.xlsx',HTML}
    for k,v in [('survey',r),('request',r['request']),('ledger',r['ledger']),('space',r['space'])]:
        name=k+'.json'
        names.add(name)
        with (stage/name).open('x',encoding='utf8') as f:
            json.dump(v,f,ensure_ascii=False,allow_nan=False,indent=2)
    return seal(stage,names)
