"""Current synthetic inputs for named historical tests. No production imports this adapter."""
from copy import deepcopy
from decimal import localcontext
from functools import cached_property
import hashlib
import json

from synthetic_authority import synthetic_authority
from synthetic_contract import assumption, cite_synthetic, item, parameter_plan, plan, planar, previous

seal = previous.seal


def reviewed(plan_input, record, path, review):
    """Bind one synthetic review document to the exact evidence root in both indexes."""
    facts = {key: value for key, value in record.items() if key not in ('provenance', 'content_hash')}
    document = {'binding': plan_input['binding'], 'review': {'field': path, 'basis': review, 'facts': facts}}
    digest = hashlib.sha256(json.dumps(document, sort_keys=True).encode()).hexdigest()
    if not record.get('provenance'):
        cite_synthetic(plan_input, record, path)
    ref, = record['provenance']
    sid = ref['source_id']
    ref.update(sha256=digest, pointer='/review')
    for index in ('source_evidence_hashes', 'provenance'):
        plan_input[index][sid]['sha256'] = digest


def bind_review_pair(p, record, path, variant, facts_a, facts_b):
    """Both pointers address reviewed facts in the same immutable synthetic source."""
    document = {'binding': p['binding'], 'field': path,
                'reviews': {'A': {'review': 'A', 'facts': facts_a},
                            'B': {'review': 'B', 'facts': facts_b}}}
    digest = hashlib.sha256(json.dumps(document, sort_keys=True).encode()).hexdigest()
    if not record.get('provenance'):
        cite_synthetic(p, record, path)
    ref, = record['provenance']
    ref.update(sha256=digest, pointer='/reviews/' + variant)
    for index in ('source_evidence_hashes', 'provenance'):
        p[index][ref['source_id']]['sha256'] = digest


def native_assumption():
    p = parameter_plan()
    leaf = dict(id='native-approved-assumption', status='approved',
                value='synthetic explicit assumption', scope={'binding': deepcopy(p['binding'])})
    p['assumptions'] = [leaf]
    cite_synthetic(p, leaf, '/assumptions/0')
    return seal(p)


def legacy_quantity(q):
    fields = ('scope', 'quantity_kind', 'approved_semantic_role', 'specification',
              'installation_method', 'computed_quantity')
    return dict({key: deepcopy(q[key]) for key in fields}, multiplier=1)


class AdaptedCases:
    """Mixed into Current. Each public test retains its historical unittest ID."""

    def operator(self):
        return self.enterContext(synthetic_authority())

    def built(self, p):
        result = self.engine.build(p, [])
        self.assertEqual(result['status'], 'built', result)
        return result['quantity']

    @cached_property
    def engine(self):
        return previous.load('design-net-quantity', 'builder.py')

    def approved_fixture(self, factory):
        # The operator receives an independently constructed, predetermined fixture.
        # Never mint receipts from the arguments observed at a Builder call.
        authorize = self.operator()
        authorize(seal(factory()), [])
        return seal(factory())

    def assert_denial(self, result, reason, status='contract_violation'):
        self.assertEqual(result['status'], status, result)
        self.assertIn(reason, result['blocking_reasons'])
        self.assertNotIn('quantity', result)

    def assert_changed_review(self, p, q):
        result = self.engine.replay_validate(seal(p), q)
        self.assertEqual(result['status'], 'replay_mismatch', result)
        self.assertTrue(result['numeric_match'])
        self.assertFalse(result['evidence_contract_match'])
        self.assertFalse(result['issued'])
        return result

    def review_pair(self, factory, select, path, old_text):
        def variant(label):
            p = factory()
            leaf = select(p)
            facts = {key: value for key, value in leaf.items() if key != 'provenance'}
            bind_review_pair(p, leaf, path, label, facts, facts)
            return seal(p)

        a = self.approved_fixture(lambda: variant('A'))
        qa = self.built(a)
        invalid = deepcopy(a)
        select(invalid)['provenance'] = [old_text]
        self.assert_denial(self.engine.replay_validate(seal(invalid), qa),
                           path + ': invalid provenance record')

        b = self.approved_fixture(lambda: variant('B'))
        qb = self.built(b)
        expected = deepcopy(a)
        self.assertEqual(select(expected)['provenance'][0]['pointer'], '/reviews/A')
        select(expected)['provenance'][0]['pointer'] = '/reviews/B'
        self.assertEqual(seal(expected), b)
        self.assertEqual(qa['computed_quantity'], qb['computed_quantity'])
        self.assertEqual(self.engine.replay_validate(b, qb)['status'], 'replay_matched')
        changed = self.engine.replay_validate(b, qa)
        self.assertEqual(changed['status'], 'replay_mismatch', path)
        self.assertTrue(changed['numeric_match'])
        self.assertFalse(changed['evidence_contract_match'])
        self.assertFalse(changed['issued'])
        frozen = deepcopy(qa['evidence_contract']['records'])
        self.assertEqual(select(frozen)['provenance'][0]['pointer'], '/reviews/A')
        select(frozen)['provenance'][0]['pointer'] = '/reviews/B'
        self.assertEqual(frozen, qb['evidence_contract']['records'])
        self.assertEqual(frozen, changed['quantity']['evidence_contract']['records'])

    def test_Pass2_test_H4_changed_spec_provenance_same_value(self):
        self.review_pair(plan, lambda p: p['specification'], '/specification',
                         'different synthetic review')

    def test_Pass2_test_H4_semantic_binding_review_must_be_frozen(self):
        def fixture():
            p = plan()
            p['semantic_gate'] = deepcopy(item()['semantic_gate'])
            return p
        self.review_pair(fixture, lambda p: p['semantic_gate']['accepted_evidence'][0],
                         '/semantic_gate/accepted_evidence/0', 'changed semantic review')

    def test_Pass3_test_assumption_positive_change_replay_mismatch(self):
        self.review_pair(lambda: assumption(plan()), lambda p: p['assumptions'][0],
                         '/assumptions/0', 'another approved synthetic source')

    def test_Pass2_test_H4_native_complete_positive(self):
        p = self.approved_fixture(plan)
        q = self.built(p)
        self.assertEqual(self.engine.replay_validate(p, q)['status'], 'replay_matched')

    def test_Pass3_test_complete_native_positive(self):
        p = self.approved_fixture(plan)
        q = self.built(p)
        self.assertEqual(q['computed_quantity']['exact_value'], '10.5')
        self.assertEqual(self.engine.replay_validate(p, q)['status'], 'replay_matched')

    def test_Pass3_test_decimal_conversion_independent_of_caller_context(self):
        p = self.approved_fixture(plan)
        expected = self.built(p)
        with localcontext() as context:
            context.prec = 1
            self.assertEqual(self.built(p), expected)

    def test_Pass3_test_positive_height_assumption(self):
        self.built(self.approved_fixture(lambda: assumption(plan())))

    def test_Pass3_test_positive_exact_mm_conversion(self):
        def fixture():
            p = plan()
            geometry = p['geometry_basis']
            geometry.update(base_length='10000', source_unit='mm')
            geometry['conversion'].update(from_unit='mm', factor='0.001')
            p['unit_conversion_contract'].update(source_unit='mm', factor='0.001')
            p['unit_execution_contract']['raw_geometry_conversion'] = deepcopy(geometry['conversion'])
            return seal(p)
        self.assertEqual(self.built(self.approved_fixture(fixture))['computed_quantity']['exact_value'], '10.5')

    def test_Pass3_test_positive_mm_execution_to_m(self):
        q = self.built(self.approved_fixture(lambda: parameter_plan(unit='mm')))
        self.assertEqual(q['computed_quantity']['reported_value'], '10.500000000')

    def check_export(self, source_hash):
        x = item()
        before = deepcopy(x)
        decision = previous.load('quantity-eligibility').resolve_eligibility(x)
        exporter = previous.load('quantity-eligibility', 'plan_v03.py')
        def fixture():
            return exporter.export_plan(deepcopy(decision), source_hash, None, plan()['reporting_policy'])
        p = self.approved_fixture(fixture)
        self.assertEqual(p['semantic_gate'], decision['semantic_gate'])
        q = self.built(p)
        self.assertEqual(q['evidence_contract']['records']['semantic_gate'], decision['semantic_gate'])
        self.assertEqual(x, before)
        self.assertFalse(p['corrections_applied']['changed_paths'])

    def test_Pass2_test_H4_eligibility_export_retains_semantic_review(self):
        self.check_export('e' * 64)

    def test_test_generalization_boundaries_test_no_correction_export_is_buildable_and_immutable(self):
        self.check_export('a' * 64)

    def check_legacy(self, p, q):
        result = self.engine.replay_validate(p, legacy_quantity(q))
        self.assertEqual(result['status'], 'replay_value_matched_legacy_evidence_incomplete')
        self.assertTrue(result['numeric_match'])
        self.assertFalse(result['evidence_contract_match'])

    def test_test_adversarial_test_S2_legacy_not_full_match(self):
        p = self.approved_fixture(parameter_plan)
        self.check_legacy(p, self.built(p))

    def test_test_plan_consistency_test_native_contract_matching_and_legacy_value_match_are_distinct(self):
        p = self.approved_fixture(parameter_plan)
        q = self.built(p)
        native = self.engine.replay_validate(p, q)
        self.assertTrue(native['numeric_match'])
        self.assertTrue(native['evidence_contract_match'])
        self.check_legacy(p, q)

    def check_duplicate(self, keys, value):
        p = self.approved_fixture(parameter_plan)
        first = self.built(p)
        authorize = self.operator()
        for key in keys:
            with self.subTest(key=key):
                expected = parameter_plan()
                expected['binding'][key] = value
                authorize(seal(expected), [deepcopy(first)])
                other = deepcopy(p)
                other['binding'][key] = value
                result = self.engine.build(seal(other), [first])
                self.assert_denial(result, 'Scope/kind/approved role already issued', 'duplicate_detected')

    def test_test_adversarial_test_S5_metadata_duplicate(self):
        self.check_duplicate(('audit_note',), 'note')

    def test_test_contract_boundaries_test_metadata_cannot_change_quantity_identity(self):
        self.check_duplicate(('audit_note', 'comment', 'timestamp', 'path'), 'nonsemantic')

    def test_test_contract_boundaries_test_native_frozen_hash_tamper(self):
        p = self.approved_fixture(parameter_plan)
        q = self.built(p)
        q['formula']['owned_adjustments'][0]['device'] = 'tampered'
        self.assert_changed_review(p, q)

    def test_test_adversarial_test_S2_replay_contract(self):
        p = self.approved_fixture(parameter_plan)
        q = self.built(p)
        for change in ('owner', 'device', 'evidence', 'assumption', 'composition', 'correction'):
            with self.subTest(change=change):
                x = deepcopy(p)
                if change == 'owner':
                    x['owned_adjustments'][0]['owner']['edge_handle'] = 'other'
                    reason = 'Foreign adjustment owner'
                elif change == 'device':
                    x['owned_adjustments'][0]['device'] = 'other'
                    self.assert_changed_review(x, q)
                    continue
                elif change == 'evidence':
                    x['source_evidence_hashes']['synthetic-review']['sha256'] = 'd' * 64
                    reason = 'Provenance/source index mismatch'
                elif change == 'assumption':
                    x['assumptions'] = [{'id': 'changed', 'value': 1}]
                    result = self.engine.replay_validate(seal(x), q)
                    self.assert_denial(result, 'Schema/eligibility admission failed', 'invalid_plan')
                    self.assertTrue(any('/assumptions/0' in e['path'] for e in result['validation_errors']))
                    continue
                elif change == 'composition':
                    x['base_path']['value'] = '10.1'
                    x['owned_adjustments'][0]['length'] = '0.1'
                    for term, value in zip(x['unit_execution_contract']['components'], ('10.1','0.1','0.3')):
                        term.update(original_value=value, normalized_value=value)
                    reason = 'Converted geometry/base path mismatch'
                else:
                    x['corrections_applied'] = dict(evidence=None, changed_paths=['/binding/drawing_ref'])
                    reason = 'Correction paths without correction evidence'
                self.assert_denial(self.engine.replay_validate(seal(x), q), reason)

    def test_Pass2_test_H3_valid_explicit_planar_rule(self):
        self.built(self.approved_fixture(planar))

    def test_Pass2_test_H4_exemption_rule_change_not_full_replay(self):
        self.review_pair(planar, lambda p: p['height_evidence']['measurement_rule'],
                         '/height_evidence/measurement_rule', 'different reviewed exemption')

    def test_Pass3_test_positive_separate_cad_scale_and_foreign_scale_rejected(self):
        def fixture():
            p = plan()
            geometry = p['geometry_basis']
            geometry.update(base_length='10000', source_unit='drawing_unit')
            scale = dict(contract_id='synthetic-reviewed-scale', version='1',
                         kind='cad_geometry_scale', status='approved', binding=deepcopy(p['binding']),
                         source_unit='drawing_unit', target_unit='m', factor='0.001')
            cite_synthetic(p, scale, '/geometry_basis/conversion/reviewed_scale_contract')
            geometry['conversion'].update(from_unit='drawing_unit', factor='0.001',
                                          conversion_kind='cad_geometry_scale',
                                          reviewed_scale_contract=seal(scale))
            p['unit_conversion_contract'] = deepcopy(scale)
            p['unit_execution_contract']['raw_geometry_conversion'] = deepcopy(geometry['conversion'])
            return seal(p)
        p = self.approved_fixture(fixture)
        self.built(p)
        conversion = p['geometry_basis']['conversion']
        scale = conversion['reviewed_scale_contract']
        scale['binding']['parent_path'] = ['foreign']
        seal(scale)
        self.assert_denial(self.engine.build(seal(p), []), 'Audit/execution scope binding mismatch')
        p['unit_conversion_contract'] = deepcopy(scale)
        p['unit_execution_contract']['raw_geometry_conversion'] = deepcopy(conversion)
        self.assert_denial(self.engine.build(seal(p), []), 'Audit/execution scope binding mismatch')

    def test_test_plan_consistency_test_changed_correction_same_id_is_not_full_replay(self):
        def fixture(label):
            p = parameter_plan()
            facts = dict(correction_id='synthetic-correction', status='approved',
                         target_object_ids=[p['object_id']], edge_handle=p['binding']['edge_handle'],
                         corrected_value=p['binding']['drawing_ref'])
            correction = dict(facts, basis='review ' + label)
            bind_review_pair(p, correction, '/corrections_applied/evidence', label,
                             dict(facts, basis='review A'), dict(facts, basis='review B'))
            p['corrections_applied'] = dict(evidence=seal(correction), changed_paths=[])
            return seal(p)
        a = self.approved_fixture(lambda: fixture('A'))
        q = self.built(a)
        b = fixture('B')
        replay = self.assert_changed_review(b, q)
        expected = deepcopy(q['evidence_contract']['records'])
        correction = expected['corrections_applied']['evidence']
        self.assertEqual(correction['basis'], 'review A')
        self.assertEqual(correction['provenance'][0]['pointer'], '/reviews/A')
        correction['basis'] = 'review B'
        correction['provenance'][0]['pointer'] = '/reviews/B'
        seal(correction)
        self.assertEqual(expected, replay['quantity']['evidence_contract']['records'])

    def test_test_s2_migration_test_complete_native_contract_matches(self):
        p = self.approved_fixture(native_assumption)
        q = self.built(p)
        for field in ('formula', 'provenance', 'assumptions', 'source_evidence_hashes', 'content_hash'):
            self.assertTrue(q[field])
        self.assertTrue(q['formula']['owned_adjustments'][0]['owner'])
        result = self.engine.replay_validate(p, q)
        self.assertEqual(result['status'], 'replay_matched')
        self.assertTrue(result['numeric_match'])
        self.assertTrue(result['evidence_contract_match'])

    def test_test_s2_migration_test_same_numbers_changed_owner_not_full_match(self):
        p = self.approved_fixture(native_assumption)
        q = self.built(p)
        p['owned_adjustments'][0]['owner']['edge_handle'] = 'foreign-edge'
        self.assert_denial(self.engine.replay_validate(seal(p), q), 'Foreign adjustment owner')

    def test_test_s2_migration_test_same_value_changed_assumptions_not_full_match(self):
        p = self.approved_fixture(native_assumption)
        q = self.built(p)
        p['assumptions'][0]['value'] = 'different approved synthetic assumption'
        self.assert_changed_review(p, q)

    def test_test_s2_migration_test_same_value_changed_provenance_not_full_match(self):
        p = self.approved_fixture(native_assumption)
        q = self.built(p)
        invalid = deepcopy(p)
        invalid['provenance']['synthetic-review']['sha256'] = 'e' * 64
        self.assert_denial(self.engine.replay_validate(seal(invalid), q), 'Provenance/source index mismatch')
        reviewed(p, p['height_evidence'], '/height_evidence', 'second independent height review')
        self.assert_changed_review(p, q)

    def test_Builder_test_determinism_no_mutation(self):
        p = self.approved_fixture(parameter_plan)
        before = deepcopy(p)
        first = self.engine.build(p, [])
        self.assertEqual(first['status'], 'built', first)
        second = self.engine.build(p, [])
        self.assertEqual(second['status'], 'built', second)
        self.assertEqual(first, second)
        self.assertEqual(p, before)

    def test_Pass3_test_assumption_conditions_unsatisfied(self):
        p = self.approved_fixture(lambda: assumption(plan()))
        self.built(p)
        p['height_evidence']['conditions'] = {'slab': 250}
        self.assert_denial(self.engine.build(seal(p), []), 'height_evidence: assumption conditions unsatisfied')

    def test_Pass3_test_nested_exemption_rule_refs_checked(self):
        p = self.approved_fixture(planar)
        self.built(p)
        p['height_evidence']['measurement_rule'].update(assumptions_required=True, assumption_refs=['absent'])
        self.assert_denial(self.engine.build(seal(p), []), 'height_evidence/measurement_rule: unresolved/unapproved assumption')

    def test_Pass3_test_source_evidence_metadata_assumption_missing(self):
        baseline = self.approved_fixture(plan)
        self.built(baseline)
        for field, mirror in (('provenance', 'source_evidence_hashes'), ('source_evidence_hashes', 'provenance')):
            with self.subTest(field=field):
                p = deepcopy(baseline)
                source = p[field]['synthetic-review']
                source.update(assumptions_required=True, assumption_refs=['absent'])
                p[mirror]['synthetic-review'] = deepcopy(source)
                self.assert_denial(self.engine.build(seal(p), []), 'provenance/synthetic-review: unresolved/unapproved assumption')
