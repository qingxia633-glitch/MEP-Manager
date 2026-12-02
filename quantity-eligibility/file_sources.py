"""Read and compare object-bound facts from the exact bytes whose digest was checked."""
import hashlib
import json
from pathlib import Path
import re

from quantity_contract import scope_identity
from evidence_identity import canonical_id

FILE_CONTRACT = 'ReviewedFileEvidence/1'


def checked_bytes(path, expected):
    try:
        raw = Path(path).read_bytes()
    except OSError as exc:
        raise ValueError('Evidence source unavailable') from exc
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError('Evidence hash mismatch')
    return raw


def source_document(raw):
    def unique_fields(pairs):
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise ValueError('Ambiguous duplicate JSON field in evidence')
        return fields

    document = json.loads(raw, object_pairs_hook=unique_fields)
    if not isinstance(document, dict):
        raise ValueError('Structured source document required')
    return document


def pointer(document, location):
    if not isinstance(location, str) or not location.startswith('/') or re.search(r'~(?![01])', location):
        raise ValueError('Expected an absolute JSON field pointer')
    try:
        for part in location[1:].split('/'):
            key = part.replace('~1', '/').replace('~0', '~')
            if isinstance(document, list):
                if not re.fullmatch(r'0|[1-9][0-9]*', key):
                    raise ValueError('Invalid array index in source pointer')
                document = document[int(key)]
            else:
                document = document[key]
    except (IndexError, KeyError, TypeError) as exc:
        raise ValueError('Source field missing: ' + location) from exc
    return document


def snapshot(value):
    if not isinstance(value, str) or not re.fullmatch('[0-9a-f]{64}', value):
        raise ValueError('Expected drawing snapshot SHA-256')
    return value


def check_scope(descriptor, binding, identity, drawing_hash):
    wanted = scope_identity(binding)
    if (scope_identity(descriptor.get('object_identity')) != wanted or scope_identity(identity) != wanted
            or snapshot(binding.get('snapshot_sha256')) != drawing_hash
            or descriptor.get('snapshot_sha256') != drawing_hash):
        raise ValueError('Source identity or drawing snapshot mismatch')
    for record in (descriptor['object_identity'], identity):
        if record.get('snapshot_sha256', drawing_hash) != drawing_hash:
            raise ValueError('Inconsistent object snapshot')


def observed_source(descriptor, document, binding):
    # Frozen research records store the whole native edge and its scoped observations.
    scope = document.get('scope')
    if not isinstance(scope, dict) or not scope.get('space') or not scope.get('segment'):
        raise ValueError('Native observation scope missing')
    drawing_hash = snapshot(scope.get('drawing_sha256'))
    identity = dict(project_id=scope.get('project_id'), drawing_ref='dwg-sha256:' + drawing_hash,
                    parent_path=scope.get('parent_path'), edge_handle=scope.get('handle'),
                    scope_type='edge', segment_id=None)
    check_scope(descriptor, binding, identity, drawing_hash)
    fields = descriptor['observations']
    if (not isinstance(fields, list) or not fields or not all(isinstance(f, str) for f in fields)
            or len(set(fields)) != len(fields)):
        raise ValueError('Unique observation pointers required')
    return dict(source_id=descriptor['source_id'], sha256=descriptor['sha256'], scope=scope,
                snapshot_sha256=drawing_hash, object_identity=identity,
                values={field: pointer(document, field) for field in fields}, status='observed')


def reviewed_source(descriptor, document, binding, kind):
    sid = canonical_id(descriptor.get('source_id'))
    identity = document.get('object_identity')
    drawing_hash = snapshot(document.get('snapshot_sha256'))
    check_scope(descriptor, binding, identity, drawing_hash)
    if document.get('source_id') != sid or canonical_id(document.get('quantity_kind')) != kind:
        raise ValueError('Source or material item identity mismatch')
    records = document.get('records')
    refs = descriptor.get('evidence_refs')
    if (not isinstance(records, dict) or not records or not isinstance(refs, list)
            or not all(isinstance(r, str) for r in refs)
            or len(refs) != len(records) or set(refs) != set(records)):
        raise ValueError('Source field inventory mismatch')
    entry = dict(file_source_contract=FILE_CONTRACT, source_id=sid, sha256=descriptor['sha256'], path=descriptor['path'],
                 object_identity=identity, snapshot_sha256=drawing_hash, quantity_kind=kind,
                 status='verified', evidence_refs=sorted(records))
    for key in ('review_status', 'authorization_ref', 'applicability'):
        if key in descriptor and (key not in document or descriptor[key] != document[key]):
            raise ValueError('Source review metadata mismatch: ' + key)
        if key in document:
            entry[key] = document[key]
    if 'review_status' in entry and entry['review_status'] not in ('reviewed', 'approved', 'supported'):
        raise ValueError('Source review is pending or rejected')
    return entry


def fact(record):
    # Citations point back to the containing file's hash. They cannot be part
    # of its own factual payload. Approval references/status and scope remain.
    if isinstance(record, dict):
        return {k: fact(v) for k, v in record.items() if k not in ('provenance', 'content_hash')}
    if isinstance(record, list):
        return [fact(v) for v in record]
    return record


def compare_record(record, location, entry, original):
    sid = entry['source_id']
    expected_pointer = '/records/' + location.replace('~', '~0').replace('/', '~1')
    if not isinstance(record, dict) or not isinstance(record.get('provenance'), list):
        raise ValueError('Source citation missing: ' + location)
    refs = [r for r in record['provenance'] if isinstance(r, dict) and r.get('source_id') == sid]
    if len(refs) != 1:
        raise ValueError('Unique field/source citation required: ' + location)
    ref = refs[0]
    if (ref.get('pointer') != expected_pointer or ref.get('binding_ref') != '/binding'
            or ref.get('evidence_ref') != location or ref.get('sha256') != entry['sha256']
            or ref.get('status') != 'verified'):
        raise ValueError('Source field binding mismatch: ' + location)
    binding = {**entry['object_identity'], 'snapshot_sha256':entry['snapshot_sha256']}
    identities = [ref.get('object_identity')]
    if 'edge_handle' in record and 'project_id' in record:
        identities.append(record)
    for key in ('object_identity', 'binding', 'owner'):
        if isinstance(record.get(key), dict):
            identities.append(record[key])
    for identity in identities:
        check_scope(entry, binding, identity, entry['snapshot_sha256'])
    # Canonical JSON distinguishes booleans from integers as well as preserving
    # the exact strings used for decimal quantities and authorization references.
    if json.dumps(fact(record), sort_keys=True, allow_nan=False) != json.dumps(original, sort_keys=True, allow_nan=False):
        raise ValueError('Field differs from source: ' + location)


def input_records(item):
    return dict(base_path=item.get('base_path'), geometry_basis=item.get('geometry'),
                height_evidence=item.get('height'), specification=item.get('specification'),
                multiplier=item.get('multiplier'), deduplication=item.get('deduplication'),
                semantic_gate=item.get('semantic_gate'), assumptions=item.get('assumptions'),
                owned_adjustments=[adj for group in ('transition','vertical','other')
                                   for adj in item.get('adjustments', {}).get(group, {}).get('items', [])])


def check_records(view, entry, document, *, exported):
    for location in entry['evidence_refs']:
        if not exported and location in ('/reporting_policy','/corrections_applied/evidence'):
            continue  # These arguments first enter through export_plan.
        record = pointer(view, location)
        if exported and location == '/deduplication':
            # plan_v02.export_plan appends these three execution annotations.
            record = {k:v for k,v in record.items()
                      if k not in ('evidence_status','execution_status','execution_basis')}
        compare_record(record, location, entry, document['records'][location])


def file_bound(plan):
    if 'file_source_contract' in plan:
        return True
    for source in plan.get('source_evidence_hashes', {}).values():
        if isinstance(source, dict) and ('file_source_contract' in source
                or {'path', 'snapshot_sha256', 'quantity_kind', 'evidence_refs'} <= source.keys()):
            return True
    # The reserved field locator also survives serialization. Losing profile
    # labels must not route a disk citation through legacy in-memory admission.
    return any(isinstance(ref, dict) and ref.get('pointer') == '/records/~1specification'
               for ref in plan.get('specification', {}).get('provenance', []))


def verify_plan_files(plan):
    if not file_bound(plan):
        return
    if plan.get('file_source_contract') != FILE_CONTRACT:
        raise ValueError('Missing or unsupported file-source contract')
    for descriptor in plan['source_evidence_hashes'].values():
        raw = checked_bytes(descriptor['path'], descriptor['sha256'])
        document = source_document(raw)
        entry = reviewed_source(descriptor, document, plan['binding'], plan['quantity_type'])
        if entry != descriptor:
            raise ValueError('Source index differs from verified file')
        check_records(plan, entry, document, exported=True)
