"""Adapt pinned ModelSpace reports and ordered block probes to native WCS witnesses."""
import hashlib
import importlib.util
import json
import math
from pathlib import Path, PureWindowsPath
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
_import_paths = sys.path.copy()
try:
    sys.path.insert(0, str(ROOT/'project-drawing-registry'))
    from registry import content_hash, file_hash, report_identity, verify_manifest, END
    sys.path.insert(0, str(ROOT/'regional-device-inventory'))
    from inventory import relation
finally:
    sys.path[:] = _import_paths

# The repository also has unrelated modules named resolver. Bind by source path.
_spec = importlib.util.spec_from_file_location('registration_geometry_connection', ROOT/'geometry-connection/resolver.py')
geometry = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(geometry)


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def checked_bytes(ref):
    data = Path(ref['path']).read_bytes()
    check(hashlib.sha256(data).hexdigest() == ref['sha256'], 'source_digest_mismatch')
    return data


def vec(v):
    return v is not None and len(v)==3 and all(math.isfinite(x) for x in v)


def records(raw):
    result = {}
    for match in re.finditer(r'(?ms)^EntityHandle="([^"\r\n]+)"\r?$(.*?)(?=^EntityHandle=|\Z)',raw):
        handle = match[1]
        check(handle not in result, 'duplicate_native_handle')
        result[handle] = 'EntityHandle="'+handle+'"\n'+match[2]
    return result


def header_dwg(raw):
    value = geometry._field(raw,'DWG')
    check(value, 'missing_source_drawing')
    return Path(str(PureWindowsPath(value))) if sys.platform=='win32' else Path(value)


def reference_transform(record, top):
    check(geometry._field(record,'DXF_Type')=='INSERT','not_insert')
    if top:
        codes = dict(re.findall(r'^BlockTransform_or_Array_DXF=\((\d+) \. ([^)]+)\)\r?$',record,re.M))
        name = geometry._field(record,'BlockName')
        pos = geometry._point(geometry._field(record,'Insertion_WCS'))
        normal = geometry._point(geometry._field(record,'Normal_DXF210'))
        check(geometry._field(record,'IsDynamicBlock') == ':vlax-false' and
              geometry._field(record,'IsDynamicBlock_Status') == 'read','dynamic_or_unknown_instance')
    else:
        codes = {k:geometry._field(record,'DXF:'+k) for k in ('41','42','43','50','70','71')}
        ent = geometry._entity(record)
        name, pos, normal = ent['block'],ent['insertion'],ent['normal']
    check(all(codes.get(k) is not None for k in ('41','42','43','50','70','71')), 'incomplete_transform')
    scale = [float(codes[k]) for k in ('41','42','43')]
    rotate = float(codes['50'])
    check(normal == [0,0,1] and vec(pos) and vec(scale) and all(v>0 for v in scale)
          and math.isfinite(rotate) and all(int(codes[k]) in (0,1) for k in ('70','71')),
          'unsupported_ocs_reflection_or_array')
    return name,dict(insertion=pos,normal=normal,scale=scale,rotation=rotate)


class NativeFrame:
    def __init__(self, project, spec):
        check(isinstance(project,str) and project.strip(),'missing_project')
        snap = spec['report']
        data = checked_bytes(snap)
        raw = data.decode('utf-8-sig')
        check(raw.rstrip().endswith(END) and re.findall(r'^ReadErrorCount=(\d+)\r?$',raw,re.M)==['0'],
              'incomplete_snapshot')
        header = raw.split('EntityHandle=',1)[0]
        ident = report_identity(raw)
        check(ident['acquisition_mode']=='ModelSpaceTopLevelAllLayers' and
              ident['model_space_top_level']=='included','modelspace_not_observed')
        manifest = spec.get('manifest')
        if manifest:
            verify_manifest(data,snap['path'],'utf-8-sig',json.loads(checked_bytes(manifest)))
        ref = ident['drawing']
        dwg = spec['dwg']
        check(file_hash(dwg['path']) == dwg['sha256'],'dwg_digest_mismatch')
        paths = {}
        def verify_origin(report):
            p = header_dwg(report)
            if p not in paths:
                # A shadow and the recorded original can have different paths.
                check(p.name==Path(dwg['path']).name and file_hash(p)==dwg['sha256'],'drawing_origin_mismatch')
                paths[p]=dwg['sha256']
        verify_origin(header)
        path = spec['instance_path']
        probes = spec['probes']
        check(isinstance(path,list) and len(path)==len(probes) and 0<len(path)<=16,'incomplete_instance_path')
        check(all(isinstance(h,str) and h for h in path),'invalid_instance_path')
        self.top = records(raw)
        check(geometry._field(raw,'SelectedEntityTotal')==str(len(self.top)), 'snapshot_object_count_mismatch')
        members = self.top
        chain = []
        names = []
        errors = []
        lineage = []
        for depth,(handle,probe) in enumerate(zip(path,probes)):
            name, transform = reference_transform(members[handle], depth==0)
            check(name not in names,'cyclic_definition')
            names.append(name)
            text = checked_bytes(probe).decode('utf-8-sig')
            verify_origin(text)
            check(re.findall(r'^Block_BEGIN="([^"]+)"\r?$',text,re.M)==[name] and
                  text.rstrip().endswith('END_OF_REPORT') and '\nBlock_END' in text, 'definition_not_complete')
            check(geometry._field(text,'DefinitionIsDynamicBlock')==':vlax-false','definition_not_static')
            path_status = geometry._field(text,'DefinitionPathStatus')
            check(path_status in ('resolved','definition_only'),'unknown_definition_path')
            if path_status=='resolved':
                check(geometry._field(text,'ParentReferenceDXF:5')==handle,'different_probe_instance')
                parent = re.findall(r'"([^"]+)"',geometry._field(text,'SourceDefinitionPath') or '')
                check(parent[-3:]==[names[-2],handle,name] if depth else parent[-1:]==[name],
                      'different_probe_parent_path')
            transform['base']=geometry._point(geometry._field(text,'DefinitionDXF:10'))
            check(vec(transform['base']), 'missing_definition_base')
            chain.append(transform)
            members=records(text)
            n=int(geometry._field(text,'ReadErrorCount'))
            check(len(members)==int(geometry._field(text,'DirectEntityCount')) and
                  len(members)==len(re.findall(r'^Entity_END\r?$',text,re.M)) and
                  n==len(re.findall(r'^BoundsError=',text,re.M)) and
                  not any(marker in text for marker in ('ENTITY_UNREADABLE','TRANSFORM_ERROR','DETAIL_ERROR')),
                  'unaccounted_probe_gap')
            errors.append(n)
            lineage.append(dict(handle=handle,definition=name,transform=transform,probe_sha256=probe['sha256']))
        self.features={}
        for handle,record in members.items():
            if geometry._field(record,'DXF_Type')!='LWPOLYLINE':
                continue
            record=record.split('Entity_END')[0]
            e=geometry._entity(record)
            check(len(e['vertices'])==int(geometry._field(record,'DXF:90')),'partial_polyline')
            if e['normal']!=[0,0,1] or not all(vec(v) for v in e['vertices']):
                continue
            layer, flags = (geometry._field(record,k) for k in ('Layer','DXF:70'))
            check(layer and flags is not None and all(math.isfinite(v) for v in e['bulges']), 'incomplete_signature')
            # Keep native decimal precision and the association of each bulge
            # with its vertex. Binary WCS rounding must never create a match.
            ordered=re.findall(r'^DXF:(10|38|42)=(.*?)\r?$',record,re.M)
            raw_vertices=[v for k,v in ordered if k=='10']
            sig=content_hash([layer,flags,ordered])
            self.features[handle]=dict(signature=sig,local=e['vertices'],raw_vertices=raw_vertices,
                                       wcs=[geometry._transform(v,chain) for v in e['vertices']])
        basis=dict(project_id=project,drawing_ref=ref,source_dwg_sha256=dwg['sha256'],report_sha256=snap['sha256'])
        unit=spec['unit']
        check(unit['status'] in ('approved','native_only','unresolved') and
              all(isinstance(unit.get(k),str) and unit[k].strip() for k in ('name','source')), 'unit_evidence_missing')
        if unit['status']=='approved':
            check(isinstance(unit.get('record'),dict),'unit_approval_record_required')
            auth=json.loads(checked_bytes(unit['record']))
            scope=auth['applicability']
            check(auth['status']=='approved' and auth['authorization_type']=='approved_assumption'
                  and auth['cad_coordinate_unit']==unit['name'] and scope['project_id']==project
                  and scope['drawing']==Path(dwg['path']).name and scope['dwg_sha256']==dwg['sha256']
                  and scope['report_sha256']==snap['sha256'] and scope['scope']=='current verified version ModelSpace',
                  'unit_approval_scope_mismatch')
        self.identity=dict(basis,drawing_instance_id=content_hash(basis),space='ModelSpace',
                           coordinate_frame='WCS_XY',instance_path=list(path),definition_snapshots=[p['sha256'] for p in probes],
                           unit=unit['name'],unit_status=unit['status'],unit_source=unit['source'])
        self.provenance=dict(report=snap,dwg=dwg,manifest=manifest,instance_chain=lineage,
                             unit_record=unit.get('record'),
                             raw_frame='entity OCS / block definition; verified +Z normal',
                             scope='direct vertices only',getter_bounds_errors=errors,
                             acquisition_dwg_pin='historical probe headers verify locator; DWG hash verified at replay')


    def endpoint(self, ref):
        """Top-level carrier paths differ from the background path used to register WCS."""
        if 'vertex_index' in ref:
            check(ref['parent_path']==self.identity['instance_path'], 'different_feature_instance')
            f=self.features[ref['handle']]
            i=ref['vertex_index']
            check(type(i) is int and 0<=i<len(f['wcs']), 'missing_native_vertex')
            return f['wcs'][i][:2]
        check(ref['parent_path']==[] and ref['side'] in ('start','end'), 'unsupported_carrier_path_or_endpoint')
        b=self.top[ref['handle']]
        typ=geometry._field(b,'DXF_Type')
        if typ=='LWPOLYLINE':
            pts=re.findall(r'^Vertex_WCS=(.*?)\r?$',b,re.M)
            check(len(pts)==2 and geometry._field(b,'Closed')=='nil' and
                  pts==[geometry._field(b,k) for k in ('FirstVertex_WCS','LastVertex_WCS')],
                  'only_open_straight_two_vertex_carriers')
            for bulge in re.findall(r'^Width_or_bulge_DXF=\(42 \. ([^)]+)\)',b,re.M):
                check(float(bulge)==0,'curved_carrier')
        elif typ=='LINE':
            pts=[geometry._field(b,k) for k in ('Start_WCS','End_WCS')]
        else:
            raise ValueError('unsupported_carrier')
        values=[geometry._point(p) for p in pts]
        check(all(vec(p) for p in values),'unresolved_native_endpoint')
        return values[int(ref['side']=='end')][:2]
