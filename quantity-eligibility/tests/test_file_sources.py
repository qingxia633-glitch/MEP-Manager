"""File-backed single-edge evidence. All records and quantities here are synthetic."""
import copy
import hashlib
import json
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'post-hardening-pass4'))
import synthetic_contract
sys.path.insert(0, str(ROOT / 'quantity-eligibility'))
from evidence import load_evidence
from executable_contract import validate_executable_plan_contract
from plan_v02 import seal
from plan_v03 import export_plan
from resolver import resolve_eligibility
import multi_source
sys.path.insert(0, str(ROOT / 'design-net-quantity'))
from builder import build, replay_validate


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
    return hashlib.sha256(path.read_bytes()).hexdigest()


def wire_item():
    """An object-bound planar exemption, no owned legs and four single conductors."""
    item = synthetic_contract.item()
    planar = synthetic_contract.planar()
    item['height'] = copy.deepcopy(planar['height_evidence'])
    item['height_requirement'] = 'not_applicable'
    item['adjustments']['transition'].update(items=[], expected_connections=[])
    # The shared fixture is extracted from an exported plan. An input inventory
    # records its reviewed scope; export supplies the execution status later.
    for key in ('evidence_status', 'execution_status', 'execution_basis'):
        item['deduplication'].pop(key, None)
    item['quantity_type_candidate'] = 'wire'
    item['specification'].update(value='BV 2.5 mm² single conductor', installation='CC')
    item['multiplier'].update(value='4', interpretation='four individual conductors')
    role = 'ordinary_lighting_branch'
    gate = item['semantic_gate']
    gate['approved_semantic_role'] = role
    gate['accepted_evidence'][0]['semantic_role'] = role
    gate['binding_targets'][0]['semantic_role'] = role
    return item, copy.deepcopy(planar['reporting_policy'])


def wire_records(item, policy):
    """Logical paths used by the v0.3 exporter and its evidence validator."""
    return {
        '/base_path': item['base_path'],
        '/height_evidence': item['height'],
        '/height_evidence/measurement_rule': item['height']['measurement_rule'],
        '/specification': item['specification'],
        '/multiplier': item['multiplier'],
        '/deduplication': item['deduplication'],
        '/geometry_basis': item['geometry'],
        '/geometry_basis/conversion': item['geometry']['conversion'],
        '/semantic_gate/accepted_evidence/0': item['semantic_gate']['accepted_evidence'][0],
        '/semantic_gate/binding_targets/0': item['semantic_gate']['binding_targets'][0],
        '/reporting_policy': policy,
    }


def source_fact(value):
    if isinstance(value, dict):
        return {k: source_fact(v) for k, v in value.items()
                if k not in ('provenance', 'content_hash')}
    if isinstance(value, list):
        return [source_fact(v) for v in value]
    return value


def wire_bundle(directory, material_review=None):
    item, policy = wire_item()
    snapshot = hashlib.sha256(b'independent synthetic drawing bytes').hexdigest()
    identity = item['measurement_scope']['binding']
    identity['snapshot_sha256'] = snapshot
    # The snapshot is an identity fact in this fixture, including each component.
    def bind_snapshot(value):
        if isinstance(value, dict):
            if all(key in value for key in ('project_id', 'drawing_ref', 'edge_handle')):
                value['snapshot_sha256'] = snapshot
            for child in value.values():
                bind_snapshot(child)
        elif isinstance(value, list):
            for child in value:
                bind_snapshot(child)
    bind_snapshot(item)
    item.pop('verified_sources')
    records = wire_records(item, policy)
    source_files = []
    by_source = {
        'synthetic-material': ['/specification', '/multiplier'],
        'synthetic-review': [path for path in records if path not in ('/specification', '/multiplier')],
    }
    for sid, paths in by_source.items():
        filename = sid + '.json'
        document = {
            'source_id': sid,
            'quantity_kind': item['quantity_type_candidate'],
            'object_identity': copy.deepcopy(identity),
            'snapshot_sha256': snapshot,
            'records': {path: source_fact(records[path]) for path in paths},
        }
        if sid == 'synthetic-material' and material_review is not None:
            document.update(copy.deepcopy(material_review))
        digest = write_json(directory / filename, document)
        source_files.append({
            'source_id': sid, 'path': filename, 'sha256': digest,
            'object_identity': copy.deepcopy(identity), 'snapshot_sha256': snapshot,
            'evidence_refs': paths,
        })
        for path in paths:
            pointer = '/records/' + path.replace('~', '~0').replace('/', '~1')
            records[path]['provenance'] = [{
                'source_id': sid, 'sha256': digest, 'status': 'verified',
                'object_identity': copy.deepcopy(identity), 'evidence_ref': path,
                'binding_ref': '/binding', 'pointer': pointer,
            }]
    seal(policy)
    return {'sources': source_files, 'objects': [item]}, policy


class FileSources(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.path = self.directory / 'bundle.json'
        grants = tempfile.TemporaryDirectory()
        self.addCleanup(grants.cleanup)
        self.grants = Path(grants.name)
        configured_root = patch.object(multi_source, 'AUTHORITY_DIR', self.grants)
        configured_root.start()
        self.addCleanup(configured_root.stop)

    def authorize_synthetic_execution(self, plan, registry):
        self.assertEqual(plan['binding']['project_id'], 'synthetic-project')
        self.assertTrue(registry)
        document = {'plan_sha256': plan['content_hash'],
                    'registry_sha256': multi_source.digest(registry),
                    'status': 'approved_for_design_net', 'source': 'synthetic-test-only-operator'}
        write_json(self.grants / (plan['content_hash'] + '.json'), document)

    def export_file(self, bundle, policy):
        write_json(self.path, bundle)
        item = load_evidence(self.path)['objects'][0]
        decision = resolve_eligibility(item)
        return export_plan(decision, hashlib.sha256(self.path.read_bytes()).hexdigest(),
                           None, policy)

    def test_rejects_descriptor_source_id_not_in_evidence_file(self):
        bundle, policy = wire_bundle(self.directory)
        descriptor = bundle['sources'][0]
        source = self.directory / descriptor['path']
        document = json.loads(source.read_text(encoding='utf-8'))
        document['source_id'] = 'other-reviewed-source'
        descriptor['sha256'] = write_json(source, document)
        for name in ('specification', 'multiplier'):
            bundle['objects'][0][name]['provenance'][0]['sha256'] = descriptor['sha256']
        with self.assertRaises(ValueError):
            self.export_file(bundle, policy)

    def test_rejects_foreign_instance_and_foreign_snapshot(self):
        for field, value in [('edge_handle', 'another-synthetic-handle'),
                             ('parent_path', ['different-instance']),
                             ('snapshot_sha256', '1' * 64)]:
            with self.subTest(field=field):
                bundle, policy = wire_bundle(self.directory)
                bundle['sources'][0]['object_identity'][field] = value
                if field == 'snapshot_sha256':
                    bundle['sources'][0]['snapshot_sha256'] = value
                with self.assertRaises(ValueError):
                    self.export_file(bundle, policy)

    def test_rich_sources_require_native_object_identity(self):
        for location in ('manifest', 'source_file'):
            with self.subTest(location=location):
                bundle, _ = wire_bundle(self.directory)
                descriptor = bundle['sources'][0]
                if location == 'manifest':
                    del descriptor['object_identity']
                else:
                    source = self.directory / descriptor['path']
                    document = json.loads(source.read_text(encoding='utf-8'))
                    del document['object_identity']
                    digest = write_json(source, document)
                    descriptor['sha256'] = digest
                    for name in ('specification', 'multiplier'):
                        bundle['objects'][0][name]['provenance'][0]['sha256'] = digest
                write_json(self.path, bundle)
                with self.assertRaises(ValueError):
                    load_evidence(self.path)

    def test_pointer_must_identify_its_own_record(self):
        bundle, policy = wire_bundle(self.directory)
        ref = bundle['objects'][0]['specification']['provenance'][0]
        ref['pointer'] = '/records/~1multiplier'
        with self.assertRaises(ValueError):
            self.export_file(bundle, policy)

    def test_missing_disk_source_is_not_filled_from_self_reported_index(self):
        bundle, policy = wire_bundle(self.directory)
        descriptor = bundle['sources'][0]
        bundle['objects'][0]['verified_sources'] = {
            descriptor['source_id']: dict(descriptor, status='verified'),
        }
        (self.directory / descriptor['path']).unlink()
        with self.assertRaises((FileNotFoundError, ValueError)):
            self.export_file(bundle, policy)

    def test_rejects_valid_digest_with_material_record_absent(self):
        bundle, policy = wire_bundle(self.directory)
        descriptor = bundle['sources'][0]
        source = self.directory / descriptor['path']
        document = json.loads(source.read_text(encoding='utf-8'))
        del document['records']['/specification']
        descriptor['sha256'] = write_json(source, document)
        for name in ('specification', 'multiplier'):
            bundle['objects'][0][name]['provenance'][0]['sha256'] = descriptor['sha256']
        with self.assertRaises(ValueError):
            self.export_file(bundle, policy)

    def test_rejects_material_value_different_from_bound_disk_record(self):
        bundle, policy = wire_bundle(self.directory)
        bundle['objects'][0]['specification']['value'] = 'different test material'
        with self.assertRaises(ValueError):
            self.export_file(bundle, policy)

    def test_external_reporting_policy_must_match_its_disk_evidence(self):
        bundle, policy = wire_bundle(self.directory)
        policy['decimal_places'] = 4
        seal(policy)
        with self.assertRaises(ValueError):
            self.export_file(bundle, policy)

    def test_missing_or_duplicate_declared_reference_rejected(self):
        for paths in [['/specification'], ['/specification', '/multiplier', '/multiplier']]:
            with self.subTest(paths=paths):
                bundle, policy = wire_bundle(self.directory)
                bundle['sources'][0]['evidence_refs'] = paths
                with self.assertRaises(ValueError):
                    self.export_file(bundle, policy)

    def test_review_fields_preserve_actual_file_values(self):
        metadata = {'review_status': 'reviewed',
                    'authorization_ref': {'review_id': 'synthetic-wire-approval', 'revision': 2},
                    'applicability': {'segment': 'single synthetic lighting edge', 'material': 'wire'}}
        bundle, policy = wire_bundle(self.directory, metadata)
        plan = self.export_file(bundle, policy)
        for key, value in metadata.items():
            self.assertEqual(plan['source_evidence_hashes']['synthetic-material'][key], value)
        self.assertEqual(build(plan, [self.prior_entry(plan)])['status'], 'blocked')

    def test_descriptors_cannot_change_source_review_fields(self):
        metadata = {'review_status': 'reviewed', 'authorization_ref': 'synthetic-review-A',
                    'applicability': {'material': 'wire', 'zone': 'A'}}
        claims = {'review_status': 'approved', 'authorization_ref': 'synthetic-review-B',
                  'applicability': {'material': 'wire', 'zone': 'B'}}
        for key, value in claims.items():
            with self.subTest(field=key):
                bundle, policy = wire_bundle(self.directory, metadata)
                bundle['sources'][0][key] = value
                with self.assertRaises(ValueError):
                    self.export_file(bundle, policy)

    def test_pending_or_denied_source_review_rejected(self):
        for status in ('pending', 'rejected'):
            with self.subTest(status=status):
                bundle, policy = wire_bundle(self.directory, {'review_status': status})
                with self.assertRaises(ValueError):
                    self.export_file(bundle, policy)

    def test_nested_binding_from_another_snapshot_rejected(self):
        bundle, policy = wire_bundle(self.directory)
        item = bundle['objects'][0]
        source = self.directory / bundle['sources'][0]['path']
        doc = json.loads(source.read_text(encoding='utf-8'))
        doc['records']['/specification']['binding']['snapshot_sha256'] = 'e' * 64
        item['specification']['binding']['snapshot_sha256'] = 'e' * 64
        digest = write_json(source, doc)
        bundle['sources'][0]['sha256'] = digest
        for field in ('specification', 'multiplier'):
            item[field]['provenance'][0]['sha256'] = digest
        with self.assertRaises(ValueError):
            self.export_file(bundle, policy)

    def test_source_json_with_duplicate_keys_is_rejected(self):
        bundle, policy = wire_bundle(self.directory)
        source = self.directory / bundle['sources'][0]['path']
        body = source.read_bytes()
        self.assertTrue(body.startswith(b'{'))
        source.write_bytes(b'{"source_id": "ambiguous-source-key", ' + body[1:])
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        bundle['sources'][0]['sha256'] = digest
        for name in ('specification', 'multiplier'):
            bundle['objects'][0][name]['provenance'][0]['sha256'] = digest
        with self.assertRaises(ValueError):
            self.export_file(bundle, policy)

    def test_two_sources_cannot_share_a_manifest_id(self):
        bundle, policy = wire_bundle(self.directory)
        bundle['sources'].append(copy.deepcopy(bundle['sources'][0]))
        with self.assertRaises(ValueError):
            self.export_file(bundle, policy)

    def test_missing_reviewed_height_exemption_stays_blocked(self):
        bundle, policy = wire_bundle(self.directory)
        del bundle['objects'][0]['height']['measurement_rule']
        with self.assertRaises(ValueError):
            self.export_file(bundle, policy)

    def test_source_order_preserves_bindings_and_measurement_inputs(self):
        bundle, policy = wire_bundle(self.directory)
        first = self.export_file(bundle, policy)
        bundle['sources'].reverse()
        second = self.export_file(bundle, policy)
        for key in ('provenance', 'source_evidence_hashes', 'specification', 'multiplier',
                    'formula_components', 'owned_adjustments'):
            self.assertEqual(first[key], second[key], key)

    def test_hash_mismatch_in_rich_manifest_is_refused(self):
        bundle, policy = wire_bundle(self.directory)
        bundle['sources'][0]['sha256'] = '0' * 64
        with self.assertRaises(ValueError):
            self.export_file(bundle, policy)

    def test_builder_rechecks_source_material_and_quantity_kind(self):
        for field in ('material', 'quantity_kind', 'source_file'):
            with self.subTest(field=field):
                bundle, policy = wire_bundle(self.directory)
                plan = self.export_file(bundle, policy)
                if field == 'material':
                    plan['specification']['value'] = 'unreviewed test material'
                    seal(plan)
                elif field == 'quantity_kind':
                    plan['quantity_type'] = 'conduit'
                    seal(plan)
                else:
                    source = self.directory / bundle['sources'][0]['path']
                    document = json.loads(source.read_text(encoding='utf-8'))
                    document['records']['/specification']['value'] = 'later source revision'
                    write_json(source, document)
                ledger = [self.prior_entry(plan)]
                self.authorize_synthetic_execution(plan, ledger)
                result = build(plan, ledger)
                self.assertIn(result['status'], ('contract_violation', 'invalid_plan', 'blocked'))
                self.assertNotIn('quantity', result)

    @staticmethod
    def prior_entry(plan):
        other_scope = dict(plan['binding'], edge_handle='separate-issued-synthetic-edge')
        return {'scope': other_scope, 'quantity_kind': 'wire',
                'approved_semantic_role': plan['approved_semantic_role']}

    def test_file_artifacts_do_not_authorize_execution(self):
        bundle, policy = wire_bundle(self.directory)
        plan = self.export_file(bundle, policy)
        original = [self.prior_entry(plan)]
        denial = build(plan, original)
        self.assertEqual(denial['status'], 'blocked')
        self.assertNotIn('quantity', denial)
        self.authorize_synthetic_execution(plan, original)
        altered = copy.deepcopy(original)
        altered[0]['scope']['edge_handle'] = 'separate-synthetic-ledger-entry'
        response = build(plan, altered)
        self.assertIn(response['status'], ('blocked', 'contract_violation'))
        self.assertNotIn('quantity', response)

    def test_issue_cli_requires_operator_receipt_before_arithmetic_for_both_profiles(self):
        bundle, policy = wire_bundle(self.directory)
        for profile, plan in [('reviewed', self.export_file(bundle, policy)),
                              ('in-memory', synthetic_contract.plan())]:
            with self.subTest(profile=profile):
                registry = [self.prior_entry(plan)]
                plan_path = self.directory / (profile + '-plan.json')
                ledger_path = self.directory / (profile + '-registry.json')
                output = self.directory / (profile + '-result.json')
                write_json(plan_path, plan)
                write_json(ledger_path, registry)
                command = ROOT / 'design-net-quantity/resolve.py'
                argv = [str(command), 'build', str(plan_path), '--registry',
                        str(ledger_path), '--output', str(output)]
                with patch.object(sys, 'argv', argv), patch(
                        'builder.localcontext', side_effect=AssertionError('unauthorized arithmetic')):
                    self.assertEqual(runpy.run_path(str(command))['main'](), 1)
                denial = json.loads(output.read_text(encoding='utf-8'))
                self.assertEqual(denial['status'], 'blocked')
                self.assertIn('authorization unavailable', denial['blocking_reasons'][0])
                self.assertNotIn('quantity', denial)
                self.assertEqual(json.loads(ledger_path.read_text(encoding='utf-8')), registry)

    def test_disk_cli_to_export_builder_and_replay(self):
        bundle, policy = wire_bundle(self.directory)
        write_json(self.path, bundle)
        output = self.directory / 'decision.json'
        subprocess.run([sys.executable, '-B', str(ROOT / 'quantity-eligibility/resolve.py'),
                        '--input', str(self.path), '--output', str(output)], check=True)
        decision = json.loads(output.read_text(encoding='utf-8'))[0]
        self.assertEqual(decision['quantity_eligibility_status'], 'eligible')
        plan = export_plan(decision, hashlib.sha256(output.read_bytes()).hexdigest(), None, policy)
        self.assertEqual(plan['schema_version'], '0.3')
        self.assertEqual(plan['owned_adjustments'], [])
        self.assertEqual(plan['height_requirement'], 'not_applicable')
        self.assertEqual(plan['source_evidence_hashes']['synthetic-material']['source_id'],
                         'synthetic-material')
        existing = [self.prior_entry(plan)]
        self.authorize_synthetic_execution(plan, existing)
        result = build(plan, existing)
        self.assertEqual(result['status'], 'built', result)
        self.assertEqual(result['quantity']['quantity_kind'], 'wire')
        self.assertEqual(result['quantity']['computed_quantity']['exact_value'], '40')
        self.assertTrue(replay_validate(plan, result['quantity'])['evidence_contract_match'])
        plan_path = self.directory / 'plan.json'
        registry_path = self.directory / 'prior-registry.json'
        quantity_path = self.directory / 'quantity.json'
        write_json(plan_path, plan)
        write_json(registry_path, existing)
        command = ROOT / 'design-net-quantity/resolve.py'
        argv = [str(command), 'build', str(plan_path), '--registry', str(registry_path),
                '--output', str(quantity_path)]
        with patch.object(sys, 'argv', argv):
            self.assertEqual(runpy.run_path(str(command))['main'](), 0)
        self.assertEqual(json.loads(quantity_path.read_text(encoding='utf-8')), result)
        repeated = existing + [result['quantity']]
        self.authorize_synthetic_execution(plan, repeated)
        self.assertEqual(build(plan, repeated)['status'], 'duplicate_detected')

    def test_legacy_bundle_retains_original_hash_only_shape(self):
        source = self.directory / 'legacy.json'
        digest = write_json(source, {'source': 'older test input'})
        write_json(self.path, {
            'sources': [{'source_id': 'legacy', 'path': source.name, 'sha256': digest}],
            'objects': [{'observation': {'source_id': 'legacy'}}],
        })
        self.assertEqual(load_evidence(self.path)['objects'][0]['verified_sources'],
                         {'legacy': {'path': str(source.resolve()), 'sha256': digest}})

    def test_composite_object_preserves_reviewed_payload(self):
        obj = {'schema_version': '0.4', 'verified_sources': {'prior': {'review_ref': 's1'}}}
        write_json(self.path, {'sources': [], 'objects': [obj]})
        self.assertEqual(load_evidence(self.path)['objects'], [obj])

    def test_existing_in_memory_v03_with_snapshot_remains_compatible(self):
        plan = synthetic_contract.plan()
        plan['binding']['snapshot_sha256'] = hashlib.sha256(b'legacy test snapshot').hexdigest()
        seal(plan)
        registry = [self.prior_entry(plan)]
        self.authorize_synthetic_execution(plan, registry)
        outcome = build(plan, registry)
        self.assertEqual(outcome['status'], 'built', outcome)
        with patch.object(multi_source, 'authority_bytes', side_effect=FileNotFoundError):
            replay = replay_validate(plan, outcome['quantity'])
            self.assertTrue(replay['evidence_contract_match'])
            self.assertFalse(replay['issued'])
            self.assertEqual(build(plan, registry)['status'], 'blocked')

    def test_source_profile_classification_cannot_grant_issue(self):
        bundle, policy = wire_bundle(self.directory)
        plan = self.export_file(bundle, policy)
        registry = [self.prior_entry(plan)]
        with patch('file_sources.file_bound', return_value=False):
            denial = build(plan, registry)
        self.assertEqual(denial['status'], 'blocked')
        self.assertNotIn('quantity', denial)

    def test_separately_sealed_plan_needs_its_own_operator_grant(self):
        plan = synthetic_contract.plan()
        registry = [self.prior_entry(plan)]
        self.authorize_synthetic_execution(plan, registry)
        updated = copy.deepcopy(plan)
        updated['binding']['snapshot_sha256'] = hashlib.sha256(b'synthetic revision').hexdigest()
        seal(updated)
        self.assertNotEqual(updated['content_hash'], plan['content_hash'])
        validate_executable_plan_contract(updated)
        denial = build(updated, registry)
        self.assertEqual(denial['status'], 'blocked')
        self.assertNotIn('quantity', denial)

    def test_disk_source_records_require_explicit_file_contract(self):
        bundle, policy = wire_bundle(self.directory)
        plan = self.export_file(bundle, policy)
        plan.pop('file_source_contract')
        for field in ('source_evidence_hashes', 'provenance'):
            for record in plan[field].values():
                record.pop('file_source_contract')
        self.assertTrue(all(source['path'] and source['snapshot_sha256'] and
                            source['quantity_kind'] == 'wire' and source['evidence_refs']
                            for source in plan['source_evidence_hashes'].values()))
        for profile in (None, 'unknown-source-format'):
            with self.subTest(profile=profile):
                if profile is not None:
                    plan['file_source_contract'] = profile
                seal(plan)
                with self.assertRaisesRegex(ValueError, 'file-source contract'):
                    validate_executable_plan_contract(plan)
                denial = build(plan, [self.prior_entry(plan)])
                self.assertEqual(denial['status'], 'contract_violation')
                self.assertNotIn('quantity', denial)

    def test_snapshot_observation_is_separate_from_reviewed_source_index(self):
        drawing_hash = hashlib.sha256(b'only a simulated drawing').hexdigest()
        source = self.directory / 'snapshot-observation.json'
        native_scope = dict(project_id='synthetic-project', drawing_sha256=drawing_hash,
                            handle='A10', parent_path=['A01'], space='ModelSpace', segment='whole')
        digest = write_json(source, {'scope': native_scope, 'wire_observation': {'count': 4}})
        binding = dict(project_id=native_scope['project_id'], drawing_ref='dwg-sha256:' + drawing_hash,
                       edge_handle='A10', parent_path=['A01'], scope_type='edge', segment_id=None,
                       snapshot_sha256=drawing_hash)
        descriptor = {'source_id': 'native-observation', 'path': source.name, 'sha256': digest,
                      'observations': ['/wire_observation/count'], 'snapshot_sha256': drawing_hash,
                      'object_identity': copy.deepcopy(binding)}
        item = {'measurement_scope': {'binding': binding}, 'quantity_type_candidate': 'wire'}
        foreign = copy.deepcopy(item)
        foreign['measurement_scope']['binding']['parent_path'] = ['A02']
        write_json(self.path, {'sources': [descriptor], 'objects': [item, foreign]})
        primary, separate = load_evidence(self.path)['objects']
        observed = primary['observed_sources']['native-observation']
        self.assertEqual(observed['status'], 'observed')
        self.assertEqual(observed['values'], {'/wire_observation/count': 4})
        self.assertEqual(primary['verified_sources'], {})
        self.assertNotIn('native-observation', separate.get('observed_sources', {}))
        self.assertEqual(resolve_eligibility(primary)['quantity_eligibility_status'], 'blocked')

    def test_same_handle_in_another_drawing_receives_no_reviewed_source(self):
        bundle, _policy = wire_bundle(self.directory)
        foreign_binding = copy.deepcopy(bundle['objects'][0]['measurement_scope']['binding'])
        foreign_binding['drawing_ref'] = 'second-reviewed-drawing.dwg'
        bundle['objects'].append({'measurement_scope': {'binding': foreign_binding},
                                  'quantity_type_candidate': 'wire'})
        write_json(self.path, bundle)
        scoped, foreign = load_evidence(self.path)['objects']
        self.assertEqual(set(scoped['verified_sources']), {'synthetic-review', 'synthetic-material'})
        self.assertEqual(foreign['verified_sources'], {})

    def test_second_scope_cannot_cite_first_objects_verified_material(self):
        bundle, _ = wire_bundle(self.directory)
        first = bundle['objects'][0]
        other = dict(copy.deepcopy(first['measurement_scope']['binding']),
                     edge_handle='second-synthetic-edge')
        second = {'quantity_type_candidate': 'wire', 'measurement_scope': {'binding': other},
                  'specification': {'binding': copy.deepcopy(other), 'value': 'test wire',
                                    'binding_status': 'unresolved', 'provenance': []}}
        bundle['objects'].append(second)
        write_json(self.path, bundle)
        scoped, unreviewed = load_evidence(self.path)['objects']
        self.assertIn('synthetic-material', scoped['verified_sources'])
        self.assertEqual(unreviewed['verified_sources'], {})
        second['specification']['provenance'] = copy.deepcopy(first['specification']['provenance'])
        write_json(self.path, bundle)
        with self.assertRaises(ValueError):
            load_evidence(self.path)

    def test_other_material_same_edge_without_review_references_is_retained(self):
        bundle, policy = wire_bundle(self.directory)
        binding = copy.deepcopy(bundle['objects'][0]['measurement_scope']['binding'])
        unresolved = {'quantity_type_candidate': 'conduit', 'measurement_scope': {'binding': binding},
                      'specification': {'binding': copy.deepcopy(binding), 'binding_status': 'unresolved',
                                        'provenance': []}}
        bundle['objects'].append(unresolved)
        write_json(self.path, bundle)
        wire, conduit = load_evidence(self.path)['objects']
        self.assertEqual(set(wire['verified_sources']), {'synthetic-review', 'synthetic-material'})
        self.assertEqual(conduit['verified_sources'], {})
        self.assertFalse(resolve_eligibility(conduit)['design_net_quantity_generation_allowed'])
        decision = resolve_eligibility(wire)
        plan = export_plan(decision, hashlib.sha256(self.path.read_bytes()).hexdigest(), None, policy)
        self.assertEqual(plan['quantity_type'], 'wire')

    def test_plain_hash_attachment_is_context_only_for_a_file_backed_item(self):
        bundle, policy = wire_bundle(self.directory)
        attachment = self.directory / 'appendix.txt'
        attachment.write_bytes(b'synthetic unattached field notes')
        descriptor = {'source_id': 'appendix', 'sha256': hashlib.sha256(attachment.read_bytes()).hexdigest(),
                      'path': attachment.name}
        bundle['sources'].append(descriptor)
        write_json(self.path, bundle)
        item = load_evidence(self.path)['objects'][0]
        self.assertNotIn('appendix', item['verified_sources'])
        self.assertEqual(item['context_sources']['appendix']['sha256'], descriptor['sha256'])
        plan = self.export_file(bundle, policy)
        self.assertNotIn('appendix', plan['source_evidence_hashes'])
        bundle['objects'][0]['specification']['provenance'][0]['source_id'] = 'appendix'
        with self.assertRaises(ValueError):
            self.export_file(bundle, policy)

    def test_legacy_bundle_rejects_mismatched_file_hash(self):
        source = self.directory / 'legacy.json'
        digest = write_json(source, {'revision': 1})
        write_json(source, {'revision': 2})
        write_json(self.path, {'sources': [
            {'source_id': 'legacy', 'path': source.name, 'sha256': digest}
        ], 'objects': [{'observation': {'source_id': 'legacy'}}]})
        with self.assertRaises(ValueError):
            load_evidence(self.path)
