"""Read-only integrity verification for structured quantity evidence bundles."""
import json
from pathlib import Path
from file_sources import checked_bytes, check_records, input_records, observed_source, reviewed_source, source_document
from quantity_contract import scope_identity

def load_evidence(path):
    path=Path(path).resolve()
    bundle=json.loads(path.read_text(encoding='utf-8-sig'))
    sources={}
    structured = {}
    has_single_edge = any(obj.get('schema_version') != '0.4' for obj in bundle['objects'])
    for s in bundle.get('sources',[]):
        p=(path.parent/s['path']).resolve()
        sid = s['source_id']
        if sid in sources:
            raise ValueError('Duplicate source id')
        digest = s['sha256'].lower()
        raw = checked_bytes(p, digest)
        sources[sid] = {'path':str(p),'sha256':digest}
        if has_single_edge and any(key in s for key in ('evidence_refs', 'observations', 'snapshot_sha256')):
            if ('observations' in s) == ('evidence_refs' in s):
                raise ValueError('Expected exactly one kind of field inventory')
            structured[sid] = ({**s, **sources[sid]}, source_document(raw))
    def cited_ids(value):
        if isinstance(value, dict):
            if 'source_id' in value:
                yield value['source_id']
            for child in value.values():
                yield from cited_ids(child)
        elif isinstance(value, list):
            for child in value:
                yield from cited_ids(child)
    consumed = set()
    for obj in bundle['objects']:
        # Upstream Gate provenance has its own source-id namespace; consume it opaquely.
        cited = {sid for key, value in obj.items() if key != 'semantic_gate' for sid in cited_ids(value)}
        if cited - sources.keys():
            raise ValueError('Unverified evidence source reference')
        # Composite plans retain their exact reviewed payload. Their evaluator
        # checks the RoutePath projection and independently resolves issue authority.
        if obj.get('schema_version')!='0.4':
            obj.pop('observed_sources', None)
            obj.pop('context_sources', None)
            obj['verified_sources'] = {sid:value for sid,value in sources.items() if sid not in structured}
            if not structured:
                continue
            binding = obj.get('measurement_scope', {}).get('binding')
            local = set()
            reviewed = {}
            for sid, (descriptor, document) in structured.items():
                if (binding is None or scope_identity(descriptor.get('object_identity')) != scope_identity(binding)
                        or descriptor.get('snapshot_sha256') != binding.get('snapshot_sha256')):
                    continue
                if 'observations' in descriptor:
                    observation = observed_source(descriptor, document, binding)
                    obj.setdefault('observed_sources', {})[sid] = observation
                else:
                    if document.get('quantity_kind') != obj.get('quantity_type_candidate'):
                        continue
                    entry = reviewed_source(descriptor, document, binding, obj.get('quantity_type_candidate'))
                    check_records(input_records(obj), entry, document, exported=False)
                    reviewed[sid] = entry
                consumed.add(sid)
                local.add(sid)
            gate_ids = set(cited_ids(obj.get('semantic_gate')))
            if ((cited | gate_ids) & structured.keys()) - local:
                raise ValueError('Object cites source evidence from a different scope')
            if reviewed:
                if obj['verified_sources']:
                    obj['context_sources'] = obj['verified_sources']
                obj['verified_sources'] = reviewed
    if structured.keys() - consumed:
        raise ValueError('Source identity missing/mismatched in evidence bundle')
    return bundle
