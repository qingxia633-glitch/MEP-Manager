"""Regression controls for field-level replay, unittest reporting, and reviewed mappings."""
from copy import deepcopy
from pathlib import Path
import inspect
import json
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import current_checks as current
from adapter_mapping import reviewed_entries, verify_mapping
from case_report import run_report


REPLAYS = {
    'test_Pass2_test_H4_changed_spec_provenance_same_value': '/specification',
    'test_Pass2_test_H4_semantic_binding_review_must_be_frozen': '/semantic_gate/accepted_evidence/0',
    'test_Pass3_test_assumption_positive_change_replay_mismatch': '/assumptions/0',
    'test_Pass2_test_H4_exemption_rule_change_not_full_replay': '/height_evidence/measurement_rule',
}


class IgnoredPointerComparison:
    """Test-only replay comparison fault; all admission, build and recomputation stay real."""
    def __init__(self, engine, path):
        self.engine = engine
        self.path = path
        self.omissions = 0

    def __getattr__(self, method):
        return getattr(self.engine, method)

    def replay_validate(self, plan, frozen):
        result = self.engine.replay_validate(plan, frozen)
        if result['status'] == 'replay_mismatch' and result['numeric_match']:
            def without_pointer(quantity):
                records = deepcopy(quantity['evidence_contract']['records'])
                leaf = records
                for token in self.path.strip('/').split('/'):
                    leaf = leaf[int(token)] if isinstance(leaf, list) else leaf[token]
                del leaf['provenance'][0]['pointer']
                return records
            if without_pointer(result['quantity']) == without_pointer(frozen):
                self.omissions += 1
                return dict(result, status='replay_matched', evidence_contract_match=True)
        return result


class FieldSensitivity(unittest.TestCase):
    def test_omitting_each_target_is_detected(self):
        for name, path in REPLAYS.items():
            with self.subTest(target=path):
                case = current.Current(name)
                comparator = IgnoredPointerComparison(case.engine, path)
                case.engine = comparator
                result = unittest.TestResult()
                case.run(result)
                self.assertEqual(comparator.omissions, 1)
                self.assertEqual(result.errors, [])
                self.assertEqual(len(result.failures), 1)
                self.assertIn('replay_matched', result.failures[0][1])
                self.assertIn(path, result.failures[0][1])


class MappingGuard(unittest.TestCase):
    def verify(self, entries):
        return verify_mapping(current.adapted_originals, current.AdaptedCases, entries, current.Current)

    def test_complete_bijection_and_missing_or_extra_entry(self):
        entries = reviewed_entries()
        suite = self.verify(entries)
        bindings = {case._testMethodName: getattr(case, case._testMethodName).__func__
                    for case in suite if case._testMethodName in entries}
        self.assertEqual(bindings, {name: vars(current.AdaptedCases)[name] for name in entries})
        self.assertEqual(len(set(bindings.values())), 29)
        first = next(iter(entries))
        for variant in [dict(list(entries.items())[1:]), dict(entries, orphan=entries[first])]:
            with self.subTest(size=len(variant)), self.assertRaisesRegex(ValueError, 'IDs differ'):
                self.verify(variant)
        variant = deepcopy(entries)
        variant[first]['original'] = list(entries.values())[1]['original']
        with self.assertRaisesRegex(ValueError, 'original method'):
            self.verify(variant)

    def test_entry_rejects_misbound_or_noncallable_replay_test(self):
        entry = Path(current.__file__)
        name = 'test_Pass3_test_complete_native_positive'
        other = 'test_Pass3_test_positive_height_assumption'
        original = reviewed_entries()[name]['original']
        script = """import runpy
import sys
from pathlib import Path
entry, fault, name, other, output = sys.argv[1:]
sys.path.insert(0, str(Path(entry).parent))
from adapted_cases import AdaptedCases
replacement = getattr(AdaptedCases, other) if fault == 'alias' else None
setattr(AdaptedCases, name, replacement)
sys.argv = [entry, output]
runpy.run_path(entry, run_name='__main__')
"""
        with tempfile.TemporaryDirectory() as tmp:
            for fault, actual in [('alias', 'adapted_cases.AdaptedCases.' + other),
                                  ('noncallable', 'NoneType')]:
                with self.subTest(fault=fault):
                    report = Path(tmp) / (fault + '.json')
                    run = subprocess.run([sys.executable, '-B', '-c', script, str(entry),
                                          fault, name, other, str(report)],
                                         capture_output=True, text=True)
                    self.assertNotEqual(run.returncode, 0)
                    self.assertIn(original, run.stderr)
                    self.assertIn('expected=adapted_cases.AdaptedCases.' + name, run.stderr)
                    self.assertIn('actual=' + actual, run.stderr)
                    self.assertNotIn('Ran ', run.stderr)
                    self.assertFalse(report.exists())

    def test_discovered_case_must_use_registered_implementation(self):
        name = 'test_Pass3_test_complete_native_positive'
        other = current.AdaptedCases.test_Pass3_test_positive_height_assumption
        with patch.object(current.Current, name, other):
            with self.assertRaisesRegex(ValueError, 'actual=adapted_cases.AdaptedCases.' + other.__name__):
                self.verify(reviewed_entries())

        names = unittest.defaultTestLoader.getTestCaseNames(current.Current)
        names.remove(name)
        with patch.object(unittest.defaultTestLoader, 'getTestCaseNames', return_value=names):
            with self.assertRaisesRegex(ValueError, name + '.*discovered=0'):
                self.verify(reviewed_entries())

    def test_original_assertion_and_helper_changes_require_review(self):
        name = 'test_test_s2_migration_test_same_value_changed_assumptions_not_full_match'
        cls, method = current.adapted_originals[name]
        actual_source = inspect.getsource
        for target in (getattr(cls, method), cls.check_numeric_only):
            def edited(func):
                source = actual_source(func)
                return source + '        self.fail("changed assertion")\n' if func is target else source
            with self.subTest(method=target.__name__), patch('adapter_mapping.inspect.getsource', edited):
                with self.assertRaisesRegex(ValueError, 'original method or dependencies changed'):
                    self.verify(reviewed_entries())


def recorder_fixture(mode):
    class Sample(unittest.TestCase):
        def test_plain(self):
            self.assertEqual(1, 1)

        def test_parts(self):
            for index, state in enumerate(variants):
                with self.subTest(index=index):
                    if state == 'failure':
                        self.fail('intentional subtest failure')
                    if state == 'error':
                        raise ValueError('intentional subtest exception')
                    self.assertTrue(True)

    variants = {'first': ['failure'], 'mixed': ['passed', 'failure'],
                'green': ['passed', 'passed'], 'error': ['error'],
                'plain_and_parts': ['passed', 'failure']}[mode]
    suite = unittest.TestSuite()
    if mode == 'plain_and_parts':
        suite.addTest(Sample('test_plain'))
    suite.addTest(Sample('test_parts'))
    return suite


class Reporting(unittest.TestCase):
    def test_child_process_exit_and_parent_rows(self):
        scenarios = {'first': ['failure'], 'mixed': ['passed', 'failure'],
                     'green': ['passed', 'passed'], 'error': ['error'],
                     'plain_and_parts': ['passed', 'failure']}
        with tempfile.TemporaryDirectory() as tmp:
            for name, states in scenarios.items():
                with self.subTest(scenario=name):
                    path = Path(tmp) / (name + '.json')
                    run = subprocess.run([sys.executable, '-B', __file__, name, str(path)],
                                         capture_output=True)
                    self.assertEqual(run.returncode, int(name != 'green'), run.stderr)
                    report = json.loads(path.read_text(encoding='utf-8'))
                    rows = report['cases']
                    self.assertEqual(len(rows), report['testsRun'])
                    self.assertEqual(len(rows), 2 if name == 'plain_and_parts' else 1)
                    self.assertEqual(len({r['test_id'] for r in rows}), len(rows))
                    self.assertEqual(report['failures'], states.count('failure'))
                    self.assertEqual(report['errors'], states.count('error'))
                    if len(rows) == 2:
                        self.assertEqual(rows[0]['raw_status'], 'passed')
                        self.assertFalse(rows[0]['subtests'])
                    parent = rows[-1]
                    self.assertTrue(parent['test_id'].endswith('.test_parts'))
                    self.assertEqual(parent['raw_status'], states[-1])
                    subs = parent['subtests']
                    self.assertEqual([s['status'] for s in subs], states)
                    for i, sub in enumerate(subs):
                        self.assertEqual(sub['parameters'], {'index': i})
                        self.assertEqual(sub['index'], i + 1)
                        self.assertIn(parent['test_id'], sub['id'])
                        if states[i] != 'passed':
                            self.assertIn('intentional subtest', sub['reason'])
                            self.assertIn('intentional subtest', parent['reason'])


if __name__ == '__main__':
    sys.exit(run_report(recorder_fixture(sys.argv[1]), sys.argv[2]))
