"""Old assertions, new explicitly synthetic/source-backed fixture factories only."""
import copy
import json
import sys
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch
from synthetic_contract import previous,plan,item,assumption,parameter_plan
from synthetic_authority import synthetic_authority
from adapted_cases import AdaptedCases
from adapter_mapping import reviewed_entries, verify_mapping
from case_report import run_report

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'outputs/post-hardening-pass4-20261009'
load=previous.load
def project_plan(kind='conduit'):
    return json.loads((OUT/('golden-'+kind+'-profile1.json')).read_text(encoding='utf-8'))['fixture']
def current_loader(folder,filename='resolver.py'):
    return load(folder,'plan_v03.py' if folder=='quantity-eligibility' and filename=='plan_v02.py' else filename)
class Current(AdaptedCases, unittest.TestCase):pass


ISSUE_CASES = {
    'test_conversion_inconsistent', 'test_formula_extra_term', 'test_locator_does_not_change_content_hash',
    'test_mixed_units', 'test_mm_conversion', 'test_multiplier', 'test_no_intermediate_rounding',
    'test_procurement_partial', 'test_replay_new_object', 'test_rounding_tie', 'test_stale_reporting_policy_hash',
    'test_synthetic',
}


def prepare_calculation_case(name, authorize):
    """Pin the inputs before the historical test makes its own copy and calls Builder."""
    p = parameter_plan(multiplier=2 if name == 'test_multiplier' else 1,
                       unit='mm' if name == 'test_mm_conversion' else 'm')
    if name == 'test_conversion_inconsistent':
        p['unit_execution_contract']['components'][0]['normalized_value'] = '11'
    elif name == 'test_formula_extra_term':
        p['formula_components']['arguments'][0]['references'].append('loss')
    elif name == 'test_mixed_units':
        p['owned_adjustments'][0]['unit'] = 'mm'
    elif name == 'test_no_intermediate_rounding':
        p['arithmetic_policy']['precision'] = 1
    elif name == 'test_procurement_partial':
        p['ConduitMaterialRequirement'] = {'status': 'partial'}
    elif name in ('test_rounding_tie', 'test_stale_reporting_policy_hash'):
        p['reporting_policy']['decimal_places'] = 0 if name == 'test_rounding_tie' else 2
        if name == 'test_rounding_tie':
            previous.seal(p['reporting_policy'])
    elif name == 'test_locator_does_not_change_content_hash':
        authorize(p, [])
        p['provenance']['route']['path'] = 'D:/another-machine/route.json'
        p['source_evidence_hashes']['route']['path'] = p['provenance']['route']['path']
    authorize(previous.seal(p), [])


def prepare_duplicate_case(stack, case, label, module, name):
    # Check the original project evidence using only the non-issuing replay API.
    engine = load('design-net-quantity', 'builder.py')
    archived = project_plan()
    frozen = module.frozen('conduit')
    replay = engine.replay_validate(archived, frozen)
    case.assertTrue(replay['numeric_match'])
    case.assertFalse(replay['issued'])
    case.assertEqual(engine.key(replay['quantity']), engine.key(frozen))
    metadata_case = name == 'test_metadata_and_native_frozen_tamper'
    if metadata_case:
        native = replay['quantity']
        case.assertEqual(engine.replay_validate(archived, native)['status'], 'replay_matched')
        native['evidence_contract']['records']['height_evidence']['status'] = 'unknown'
        case.assertEqual(engine.replay_validate(archived, native)['status'], 'replay_mismatch')

    # Run the original issue/duplicate assertions with independently grantable synthetic inputs.
    p = parameter_plan()
    prior = dict(scope=copy.deepcopy(p['binding']), quantity_kind=p['quantity_type'],
                 approved_semantic_role=p['approved_semantic_role'], specification=p['specification']['value'],
                 installation_method=p['specification']['installation'], multiplier=1,
                 computed_quantity={'reported_value': '10.5', 'unit': 'm'})
    authorize = stack.enter_context(synthetic_authority())
    stack.enter_context(patch.object(module, 'plan', parameter_plan))
    # The migrated Builder wrapper references its imported historical Builder module.
    fixture_module = module.old_builder if label == 'SourceBackedBuilder' else module
    stack.enter_context(patch.object(fixture_module, 'frozen', lambda kind: copy.deepcopy(prior)))
    if metadata_case:
        synthetic_replay = engine.replay_validate(p, prior)
        case.assertTrue(synthetic_replay['numeric_match'])
        p['binding']['audit_note'] = 'test metadata'
        authorize(previous.seal(p), [synthetic_replay['quantity']])
    else:
        authorize(p, [prior])


adapted_originals = {}


def attach(label,cls,module,replacements):
    for name in unittest.defaultTestLoader.getTestCaseNames(cls):
        if 'test_' + label + '_' + name in vars(AdaptedCases):
            key = 'test_' + label + '_' + name
            if key in adapted_originals:
                raise ValueError('Duplicate historical mapping: ' + key)
            adapted_originals[key] = (cls, name)
            continue  # Current synthetic inputs for this exact historical case.
        def test(self,name=name,cls=cls,module=module,replacements=replacements):
            with ExitStack() as stack:
                for key,value in replacements.items():
                    if key=='load' and name=='test_G2_no_correction':value=load
                    if hasattr(module,key):stack.enter_context(patch.object(module,key,value))
                if cls is previous.Admission:stack.enter_context(patch.object(cls,'assumed_plan',staticmethod(lambda:assumption(plan()))))
                if label == 'Builder' and name in ISSUE_CASES:
                    prepare_calculation_case(name, stack.enter_context(synthetic_authority()))
                if ((label in ('Builder', 'SourceBackedBuilder') and name == 'test_duplicate') or
                        (label == 'SourceBackedSafety' and name == 'test_metadata_and_native_frozen_tamper')):
                    prepare_duplicate_case(stack, self, label, module, name)
                case=cls(name)
                case.subTest = self.subTest
                case.setUp()
                try:getattr(case,name)()
                finally:case.tearDown()
        setattr(Current,'test_'+label+'_'+name,test)

attach('Pass3',previous.Admission,previous,dict(complete_plan=plan,item=item))
pass2=load('post-hardening-pass2/tests','test_pass2.py')
attach('Pass2',pass2.Pass2,pass2,dict(plan=plan,item=item,load=current_loader))
builder=load('design-net-quantity/tests','test_builder.py')
attach('Builder',builder.BuilderTests,builder,dict(plan=project_plan,synthetic=parameter_plan))
for file in sorted((ROOT/'safety-hardening').glob('test_*.py')):
    module=load('safety-hardening',file.name)
    for cls in list(vars(module).values()):
        if isinstance(cls,type) and issubclass(cls,unittest.TestCase) and cls.__module__==module.__name__:
            attach(file.stem,cls,module,dict(plan=parameter_plan,item=item,load=current_loader,policy=lambda:plan()['reporting_policy']))
migration=load('contract-migration/tests','test_migration.py')
for cls in (migration.SourceBackedSafety,migration.SourceBackedBuilder,migration.SourceBackedGate,migration.SourceBackedEligibility):
    cls.setUpClass()
    attach(cls.__name__,cls,migration,dict(plan=project_plan))

suite = verify_mapping(adapted_originals, AdaptedCases, reviewed_entries(), Current)

if __name__ == '__main__':
    sys.exit(run_report(suite, OUT / sys.argv[1]))
