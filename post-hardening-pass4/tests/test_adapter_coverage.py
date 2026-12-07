"""The synthetic operator is scoped to one fixture, one sealed plan and one registry."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from synthetic_authority import synthetic_authority
from synthetic_contract import parameter_plan, previous


class OperatorIsolation(unittest.TestCase):
    def test_operator_rejects_other_object_or_registry_scope(self):
        p = parameter_plan()
        other = deepcopy(p)
        other['binding']['project_id'] = 'foreign-synthetic-project'
        previous.seal(other)
        with synthetic_authority() as authorize:
            for candidate, registry in ((other, []), (p, [{'scope': other['binding']}])):
                with self.subTest(project=candidate['binding']['project_id'], rows=len(registry)):
                    with self.assertRaisesRegex(ValueError, 'synthetic fixture and its own inventory'):
                        authorize(candidate, registry)

    def test_receipt_lifetime_registry_and_review_status(self):
        p = parameter_plan()
        engine = previous.load('design-net-quantity', 'builder.py')
        import multi_source
        deployment_root = multi_source.AUTHORITY_DIR
        with synthetic_authority() as authorize:
            directory = multi_source.AUTHORITY_DIR
            self.assertNotEqual(directory, deployment_root)
            def blocked(registry, reason):
                denial = engine.build(p, registry)
                self.assertEqual(denial['status'], 'blocked', denial)
                self.assertEqual(denial['blocking_reasons'], [reason])
                self.assertNotIn('quantity', denial)
            blocked([], 'Independent plan and registry authorization unavailable')
            authorize(p, [])
            built = engine.build(p, [])
            self.assertEqual(built['status'], 'built', built)
            full_registry = [built['quantity']]
            blocked(full_registry, 'Independent plan and registry authorization mismatch')
            authorize(p, full_registry)
            duplicate = engine.build(p, full_registry)
            self.assertEqual(duplicate['status'], 'duplicate_detected')
            path = directory / (p['content_hash'] + '.json')
            receipt = json.loads(path.read_text(encoding='utf-8'))
            self.assertEqual(receipt['source'], 'synthetic-test-only-operator')
            receipt['status'] = 'pending'
            path.write_text(json.dumps(receipt), encoding='utf-8')
            blocked(full_registry, 'Independent plan and registry authorization mismatch')
        self.assertEqual(multi_source.AUTHORITY_DIR, deployment_root)
        self.assertFalse(directory.exists())
