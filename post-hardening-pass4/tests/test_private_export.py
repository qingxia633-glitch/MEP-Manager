"""Real eligibility to non-issuing replay. Never issue, regenerate or edit private records."""
from copy import deepcopy
from pathlib import Path, PureWindowsPath
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_adapter import OUT, ROOT, VERSIONS, pointer, previous, read, sha


class PrivateExport(unittest.TestCase):
    def setUp(self):
        self.baseline = read(OUT / 'baseline.json')['hashes']
        self.migration = previous.load('contract-migration/tests', 'test_migration.py')
        self.engine = previous.load('design-net-quantity', 'builder.py')
        self.exporter = previous.load('quantity-eligibility', 'plan_v03.py')

    def archived(self, path):
        self.assertEqual(sha(ROOT / path), self.baseline[path], path)
        return read(ROOT / path)

    def inputs(self, kind):
        """Cite the original eligibility fields at their executable paths, before resolution."""
        source = f'outputs/post-hardening-pass3-20261008/golden-{kind}-eligibility-v3.json'
        policy_path = 'outputs/quantity-build-plan-v02/project-numeric-reporting-policy.json'
        documents = {'eligibility': self.archived(source), 'policy': self.archived(policy_path)}
        paths = {'eligibility': source, 'policy': policy_path}
        item = deepcopy(documents['eligibility']['fixture'])
        policy = deepcopy(documents['policy'])
        self.assertEqual(item['quantity_type_candidate'], kind)
        scope = item['measurement_scope']['binding']
        gate = item['semantic_gate']
        # Rebase the archived absolute locators onto verified local copies only.
        for sid, ref in item['verified_sources'].items():
            locator = PureWindowsPath(ref['path']).as_posix()
            path, = [p for p in self.baseline if locator.endswith('/' + p)]
            self.assertEqual(ref['sha256'], self.baseline[path])
            documents[sid] = self.archived(path)
            paths[sid] = path
        for path, expected in documents['route']['sourceHashes'].items():
            self.assertEqual(self.baseline[path], expected)
            self.assertEqual(sha(ROOT / path), expected)
        for link in gate['provenance']['project_evidence']:
            if 'path' in link:
                locator = PureWindowsPath(link['path']).as_posix()
                path, = [p for p in [*paths.values(), 'outputs/golden-local-bus-20261004/evidence.json',
                                     'project-evidence-gate/project-evidence/garage-golden.json']
                         if locator.endswith('/' + p)]
                self.assertEqual(sha(ROOT / path), link['sha256'])

        index = {}

        def cite(record, target, archive=None):
            original = record['provenance']
            self.assertTrue(original)
            if archive:
                sid, location = archive
                self.assertEqual(pointer(documents[sid], location), original)
                original = [dict(source_id=sid, pointer=location)]
            refs = []
            for link in original:
                sid = link['source_id']
                pointer(documents[sid], link['pointer'])
                common = dict(source_id=sid, status='verified', sha256=self.baseline[paths[sid]],
                              object_identity=deepcopy(scope))
                entry = index.setdefault(sid, dict(common, path=paths[sid], evidence_refs=[]))
                entry['evidence_refs'].append(target)
                refs.append(dict(common, evidence_ref=target, binding_ref='/binding', pointer=link['pointer']))
            record['provenance'] = refs

        # The reviewed assertion belongs to this exact target, not to all edges of that role.
        evidence, = gate['accepted_evidence']
        target, = gate['binding_targets']
        self.assertEqual(target['evidence_ids'], [evidence['evidence_id']])
        self.assertEqual(evidence['semantic_role'], gate['approved_semantic_role'])
        self.assertEqual(evidence['assertion'], 'affirm')
        self.assertEqual(target['binding_id'], evidence['binding_id'])
        for key in ('semantic_role', 'assertion'):
            self.assertEqual(target.setdefault(key, evidence[key]), evidence[key])
        for group in ('accepted_evidence', 'binding_targets'):
            dest = '/semantic_gate/' + group + '/0'
            cite(gate[group][0], dest, ('eligibility', '/fixture' + dest + '/provenance'))
        for key in ('base_path', 'multiplier', 'specification', 'deduplication'):
            cite(item[key], '/' + key)
        cite(item['geometry'], '/geometry_basis')
        cite(item['geometry']['conversion'], '/geometry_basis/conversion')
        cite(item['height'], '/height_evidence')
        for i, adjustment in enumerate(item['adjustments']['transition']['items']):
            cite(adjustment, f'/owned_adjustments/{i}')
        for i, assumption in enumerate(item['assumptions']):
            cite(assumption, f'/assumptions/{i}')
        cite(policy, '/reporting_policy', ('policy', '/provenance'))
        item['verified_sources'] = index
        item['admission_contracts'] = dict(VERSIONS)
        return item, previous.seal(policy), documents

    def export(self, kind):
        item, policy, docs = self.inputs(kind)
        before = deepcopy(item)
        decision = previous.load('quantity-eligibility').resolve_eligibility(item)
        self.assertEqual(item, before)
        self.assertEqual(decision['quantity_eligibility_status'], 'eligible', decision['blocking_reasons'])
        self.assertIs(decision['quantity_generated'], False)
        self.assertEqual(decision['object_id'], item['object_id'])
        self.assertEqual(decision['provenance'], item['verified_sources'])
        draft = decision['quantity_formula_plan']
        self.assertEqual(draft['binding'], item['measurement_scope']['binding'])
        self.assertEqual(draft['semantic_gate'], item['semantic_gate'])
        digest = self.migration.digest(decision)
        plan = self.exporter.export_plan(decision, digest, None, policy)
        self.assertEqual(plan['schema_version'], '0.3')
        self.assertEqual(self.migration.digest(decision), digest)
        self.assertEqual(plan['source_decision_artifact_hash'], digest)
        self.assertEqual(plan['source_build_plan_hash'], self.migration.digest(draft))
        self.assertEqual(plan['source_evidence_hashes'], item['verified_sources'])
        self.assertEqual(plan['height_evidence'], item['height'])
        self.assertEqual(plan['geometry_basis'], item['geometry'])
        self.assertEqual(plan['assumptions'], item['assumptions'])
        self.assertEqual(plan['object_id'], item['object_id'])
        self.assertEqual(plan['quantity_type'], kind)
        self.assertEqual(plan['corrections_applied'], dict(evidence=None, changed_paths=[]))
        self.assertEqual(plan['reporting_policy'], policy)
        self.assertEqual(plan['owned_adjustments'], item['adjustments']['transition']['items'])
        for key in ('semantic_gate', 'binding', 'specification', 'multiplier', 'base_path'):
            self.assertEqual(plan[key], draft[key])
        return plan, docs

    def check_replay(self, kind):
        plan, docs = self.export(kind)
        self.archived(f'outputs/source-backed-contract-migration-20261008/fixtures/golden-{kind}-plan-v2.json')
        frozen = self.migration.frozen(kind)
        binding = plan['binding']
        self.assertEqual(binding, frozen['scope'])
        spec, = plan['specification']['provenance']
        factor, = plan['multiplier']['provenance']
        self.assertEqual((spec['source_id'], factor['source_id']), ('formal', 'formal'))
        self.assertEqual(factor['pointer'], spec['pointer'] + '/countMultiplier')
        row = pointer(docs['formal'], spec['pointer'])
        self.assertEqual(frozen['source_sha256'], plan['provenance']['formal']['sha256'])
        self.assertEqual(row['installation'], plan['specification']['installation'])
        scope_ref, = docs['eligibility']['fixture']['measurement_scope']['provenance']
        self.assertEqual(scope_ref, dict(source_id='formal', pointer=spec['pointer'] + '/scope'))
        self.assertEqual(row['id'], frozen['source_id'])
        self.assertEqual(row['spec'], plan['specification']['value'])
        self.assertEqual(plan['multiplier']['value'], row['countMultiplier'])
        self.assertEqual(row['routeRef'], plan['provenance']['route']['path'])
        route = docs['route']
        self.assertEqual(plan['base_path']['value'], route['slabFollowingLengthMeters'])
        for adj, transition, owner in zip(plan['owned_adjustments'], route['endpointTransitions'],
                                          row['transitionOwnership'], strict=True):
            self.assertEqual(adj['owner'], binding)
            self.assertEqual(owner['routeEdgeRef'], binding['edge_handle'])
            for record in (transition, owner):
                self.assertEqual((adj['device'], adj['length']), (record['deviceRef'], record['lengthMeters']))

        legacy = self.engine.replay_validate(plan, frozen)
        self.assertEqual(legacy['status'], 'replay_value_matched_legacy_evidence_incomplete')
        self.assertTrue(legacy['numeric_match'])
        self.assertFalse(legacy['evidence_contract_match'])
        self.assertIs(legacy['issued'], False)
        q = legacy['quantity']
        self.assertEqual(q['computed_quantity']['exact_value'], route['totalLengthMeters'])
        self.assertEqual(q['computed_quantity']['reported_value'], row['value'])
        self.assertEqual(q['formula']['multiplier']['value'], row['countMultiplier'])
        self.assertEqual(q['source_build_plan_hash'], plan['content_hash'])
        self.assertEqual(q['evidence_contract']['version'], '2')
        records = q['evidence_contract']['records']
        for key in ('binding', 'approved_semantic_role', 'semantic_gate', 'provenance',
                    'admission_contracts', 'owned_adjustments', 'source_evidence_hashes', 'base_path',
                    'geometry_basis', 'specification', 'height_evidence', 'reporting_policy', 'multiplier',
                    'assumptions', 'deduplication', 'unit_execution_contract', 'unit_conversion_contract',
                    'corrections_applied', 'formula_components', 'arithmetic_policy', 'height_requirement'):
            self.assertEqual(records[key], plan[key], key)
        self.assertEqual(records['approved_semantic_binding'], plan.get('approved_semantic_binding'))
        native = self.engine.replay_validate(plan, q)
        self.assertEqual(native['status'], 'replay_matched')
        self.assertTrue(native['numeric_match'])
        self.assertTrue(native['evidence_contract_match'])
        self.assertIs(native['issued'], False)
        self.assertEqual(native['quantity'], q)
        return plan, q

    def test_real_conduit_export_replay(self):
        self.check_replay('conduit')

    def test_real_wire_export_replay(self):
        self.check_replay('wire')

    def test_export_rejects_misbound_evidence_ref(self):
        item, policy, _ = self.inputs('wire')
        decision = previous.load('quantity-eligibility').resolve_eligibility(item)
        self.assertEqual(decision['quantity_eligibility_status'], 'eligible')
        decision['quantity_formula_plan']['specification']['provenance'][0]['evidence_ref'] = '/multiplier'
        with self.assertRaisesRegex(ValueError, '^/specification: source hash/status/evidence binding mismatch$'):
            self.exporter.export_plan(decision, self.migration.digest(decision), None, policy)

    def test_same_amount_different_frozen_source(self):
        plan, quantity = self.check_replay('conduit')
        altered = deepcopy(quantity)
        records = altered['evidence_contract']['records']
        other = self.archived('outputs/post-hardening-pass3-20261008/golden-wire-eligibility-v3.json')
        foreign = other['fixture']['specification']['provenance'][0]['pointer']
        citation = records['specification']['provenance'][0]
        self.assertNotEqual(citation['pointer'], foreign)
        citation['pointer'] = foreign
        altered['evidence_contract_digest'] = self.engine.digest(
            self.engine.evidence_content(altered['evidence_contract']))
        altered['content_hash'] = self.engine.digest(self.engine.semantic_content(altered))
        result = self.engine.replay_validate(plan, altered)
        self.assertEqual(result['status'], 'replay_mismatch')
        self.assertTrue(result['numeric_match'])
        self.assertFalse(result['evidence_contract_match'])
        self.assertIs(result['issued'], False)
