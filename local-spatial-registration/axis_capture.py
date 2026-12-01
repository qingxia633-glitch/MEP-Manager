"""Read the pinned, getter-only axis batch and its separately recorded DBMOD trace."""
import re
from pathlib import Path
from native_frame import check, checked_bytes, geometry, header_dwg, records

field = geometry._field


def read_batch(text, pin, path, names, snapshot, dwg):
    check(pin['snapshot_sha256'] == snapshot and pin['dwg_sha256'] == dwg,
          'foreign_axis_acquisition')
    check(header_dwg(text).resolve() == Path(pin['shadow']).resolve(), 'wrong_active_document')
    check(text.rstrip().endswith('\nEND_OF_REPORT') and not re.search(
        r'^(?:INCOMPLETE|.*Error)=', text, re.M), 'incomplete_axis_acquisition')
    stages = ['before_idle', 'after_idle', 'after_reader_load']
    instances, blocks, owners = {}, {}, {}
    chain = []
    seen = set()
    for chunk in re.split(r'(?=^(?:InstanceHandle|Block_BEGIN)=)', text, flags=re.M)[1:]:
        if chunk.startswith('InstanceHandle='):
            handle = field(chunk, 'InstanceHandle')
            parent = field(chunk, 'ParentBlock')
            owner = field(chunk, 'OwnerBTR')
            check(owner and owner.strip(), 'missing_batch_owner')
            check(handle not in instances and field(chunk,'InstanceDXF:0') == 'INSERT'
                  and field(chunk,'InstanceDXF:5') == handle, 'invalid_batch_instance')
            if chain:
                check(parent == field(instances[chain[-1]],'InstanceDXF:2'), 'batch_parent_mismatch')
            else:
                check((parent or '').casefold() == '*model_space' and (field(chunk,'InstanceDXF:410') or '').casefold() == 'model',
                      'batch_root_not_modelspace')
            if parent in owners:
                check(owner == owners[parent], 'batch_owner_mismatch')
            chain.append(handle)
            instances[handle] = chunk
            stages.append('identity/' + handle)
            continue
        name = field(chunk,'Block_BEGIN')
        ids = tuple(re.findall(r'"([^"]+)"',field(chunk,'FullInstancePath')))
        check(ids == tuple(chain) and ids not in blocks and name == field(instances[chain[-1]],'InstanceDXF:2')
              and field(chunk,'DefinitionDXF:2') == name and field(chunk,'IsDynamicBlock') == ':vlax-false'
              and chunk.splitlines().count('Block_END') == 1, 'invalid_batch_definition')
        members = records(chunk)
        check(len(members) == int(field(chunk,'DirectEntityCount')) == chunk.splitlines().count('Entity_END'),
              'partial_batch_definition')
        stages.append('definition_header')
        for handle, member in members.items():
            check(handle not in seen and field(member,'DXF:5') == handle
                  and field(member,'DXF:0') == field(member,'DXF_Type'), 'invalid_batch_member')
            seen.add(handle)
            stages.extend(['before_entity/'+handle,'after_entity/'+handle])
        blocks[ids] = chunk
        btr = field(chunk,'BTRHandle')
        check(btr and btr.strip(), 'missing_batch_definition_identity')
        owners[name] = btr
    trace = checked_bytes(pin['trace']).decode('utf-8-sig').splitlines()
    check(trace == [s+'|0' for s in stages+['after_definitions','after_close']], 'dirty_or_partial_axis_trace')
    key = tuple(path)
    check(len(set(path))==len(path) and key in blocks and [field(instances[h],'InstanceDXF:2') for h in key] == names,
          'different_axis_instance')
    return blocks[key], [instances[h] for h in key]
