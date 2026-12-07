"""Per-parent unittest reports for the current contract adapter."""
import json
from pathlib import Path
import sys
import unittest

BUILDER = str(Path(__file__).resolve().parents[1] / 'design-net-quantity/builder.py')


class CaseResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.cases = []
        self.active = {}

    def row(self, test):
        if test not in self.active:
            row = dict(test_id=test.id(), raw_status='passed', subtests=[],
                       builder_admission_observations=[])
            self.active[test] = row
            self.cases.append(row)
        return self.active[test]

    def startTest(self, test):
        super().startTest(test)
        observations = self.row(test)['builder_admission_observations']
        self.previous_profile = sys.getprofile()

        def observe(frame, event, value):
            code = frame.f_code
            if (event == 'return' and code.co_filename == BUILDER
                    and code.co_name in ('build', 'replay_validate') and isinstance(value, dict)):
                observations.append(dict(method=code.co_name, status=value.get('status'),
                                         blocking_reasons=value.get('blocking_reasons', [])))
        sys.setprofile(observe)

    def stopTest(self, test):
        sys.setprofile(self.previous_profile)
        self.active.pop(test, None)
        super().stopTest(test)

    def mark(self, test, status, reason):
        row = self.row(test)
        rank = {'passed': 0, 'skipped': 1, 'failure': 2, 'error': 3}
        if rank[status] >= rank[row['raw_status']]:
            row.update(raw_status=status, reason=reason)

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        status = 'passed'
        reason = None
        if err is not None:
            status = 'failure' if issubclass(err[0], test.failureException) else 'error'
            reason = self._exc_info_to_string(err, subtest)
            self.mark(test, status, reason)
        self.record_subtest(test, subtest, status, reason)

    def record_subtest(self, test, subtest, status, reason):
        entries = self.row(test)['subtests']
        entries.append(dict(index=len(entries) + 1, id=subtest.id(), parameters=dict(subtest.params),
                            status=status, reason=reason))

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.mark(test, 'failure', self._exc_info_to_string(err, test))

    def addError(self, test, err):
        super().addError(test, err)
        self.mark(test, 'error', self._exc_info_to_string(err, test))

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        if hasattr(test, 'test_case') and test.test_case in self.active:
            self.record_subtest(test.test_case, test, 'skipped', reason)
        else:
            self.mark(test, 'skipped', reason)

    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test)
        self.mark(test, 'failure', 'unexpected success')

    def addExpectedFailure(self, test, err):
        super().addExpectedFailure(test, err)
        self.mark(test, 'skipped', self._exc_info_to_string(err, test))


def run_report(suite, output):
    result = unittest.TextTestRunner(verbosity=2, resultclass=CaseResult).run(suite)
    with Path(output).open('x', encoding='utf-8') as stream:
        json.dump(dict(testsRun=result.testsRun, failures=len(result.failures),
                       errors=len(result.errors), cases=result.cases),
                  stream, ensure_ascii=False, indent=2, default=str)
    return int(not result.wasSuccessful())
