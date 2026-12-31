"""Optional operator-initiated drawing-copy conversion. The result is not an approval."""
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tempfile
import time

from socket_budget import require
from cad_dxf import Drawing


def core():
    return next((p for y in range(2027,2017,-1)
                 if (p:=Path(r'C:\Program Files\Autodesk')/f'AutoCAD {y}'/'accoreconsole.exe').is_file()),None)


def inspect_copy(path):
    data=path.read_bytes()
    pin=hashlib.sha256(data).hexdigest()
    require(0<len(data)<=512*1024**2,'无有效 DXF 或副本过大')
    db=Drawing(path,pin,allow_cm=True)
    types=db.counts
    counts=Counter(int(x.strip()) for x in data.splitlines()[::2] if x.strip().isdigit())
    text=sum(types[t] for t in ('TEXT','MTEXT','ATTRIB'))
    geometry=sum(types[t] for t in ('LINE','POLYLINE','LWPOLYLINE','ARC','CIRCLE','INSERT'))
    require(geometry and text,'图元或文字缺失，请在有相应对象解释能力的宿主中检查副本')
    xrefs=sum(1 for r in db.raw.values() if r['0'][0]=='BLOCK' and int(r.get('70',['0'])[0])&12)
    alerts=[m for n,m in [(xrefs,'存在外部参照，请检查子图是否齐全'),
                          (types['ACAD_PROXY_ENTITY'],'有代理对象，须核对图形及属性'),
                          (len(db.issues),'部分对象或文字无法可靠解读')] if n]
    return dict(warnings=alerts,arcs=types['ARC'],attributes=types['ATTRIB'],xrefs=xrefs,
                unit={'0':'未声明','4':'mm','5':'cm'}[db.header['$INSUNITS']],
                polylines=types['POLYLINE']+types['LWPOLYLINE'],
                sha256=pin,layer=types['LAYER'],blocks=types['INSERT'],geometry=geometry,
                texts=text,colour_fields=counts[62]+counts[420],proxy=types['ACAD_PROXY_ENTITY'],
                source_equivalence=None,quantity=None)


def convert(root,name,pin,consent,progress,cancel):
    from trial_app import inputs,safe_child,filename
    require(consent is True and filename(name).lower().endswith('.dwg'),'请确认本机授权和图纸转换范围')
    require((root/'draft.json').is_file() and not (root/'project-card.json').exists(),
            '仅新项目导入时可生成分析副本')
    source=root/'inputs'/name
    require(inputs(source.parent).get(name)==pin,'图版已变，请重新选择')
    with source.open('rb') as f:
        ver=f.read(6)
    require(re.fullmatch(rb'AC\d{4}',ver),'不能识别 DWG 版本，请核对原件')
    exe=core()
    require(exe,'没有受支持的本机转换组件。请在授权 CAD 内另存为 2004 文本 DXF')
    dest=safe_child(root/'转换副本'/secrets.token_hex(8))
    dest.mkdir(parents=True)
    with tempfile.TemporaryDirectory(prefix='CAD4-') as td:
        work=Path(td)
        copy=work/'source.dwg'
        shutil.copyfile(source,copy)
        require(hashlib.sha256(copy.read_bytes()).hexdigest()==pin,'图版已变化')
        script=work/'to-dxf.scr'
        script.write_bytes(b'_.DXFOUT\r\nresult.dxf\r\n_Version\r\n2004\r\n16\r\n_.QUIT\r\n_Y\r\n')
        progress('正在本机转换独立副本，尚未导入。最长等待三分钟')
        with subprocess.Popen([str(exe),'/isolate','CAD4'+secrets.token_hex(6),str(work/'profile'),
                              '/i',str(copy),'/s',str(script)],cwd=work,stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                              creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as proc:
            deadline=time.monotonic()+180
            while proc.poll() is None:
                if cancel.wait(.25) or time.monotonic()>deadline:
                    proc.terminate()
                    raise ValueError('转换停止，原件保留。可用授权 CAD 另存 2004 文字 DXF')
        result=work/'result.dxf'
        require(proc.returncode==0 and result.is_file() and not result.is_symlink(),
                '未能完成本机转换，请检查许可、代理对象或在授权 CAD 中另存 2004 文本 DXF')
        try:
            check=inspect_copy(result)
        except Exception as exc:
            raise ValueError('转换件未通过编码、单位、文字或几何检查，需人工另存并核对') from exc
        require(not cancel.is_set() and inputs(source.parent).get(name)==pin,'已取消或来源变化')
        out=dest/'分析副本.dxf'
        shutil.copyfile(result,out)
        require(hashlib.sha256(out.read_bytes()).hexdigest()==check['sha256'],'副本不一致')
        receipt=dict(shadow_unchanged=copy.exists() and hashlib.sha256(copy.read_bytes()).hexdigest()==pin,source=name,original=pin,version=ver.decode(),created=time.time(),
                     converter=exe.parent.name,copy=out.name,inspect=check)
        (dest/'来源对照.txt').write_text(json.dumps(receipt,ensure_ascii=False,indent=2),'utf-8-sig')
        return dict(path=str(dest),**check)
