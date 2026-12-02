"""Private operator receipts for the single-edge synthetic regression fixture."""
from contextlib import contextmanager
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from synthetic_contract import PLAN_TEMPLATE


@contextmanager
def synthetic_authority():
    module_dir = Path(__file__).resolve().parents[1] / 'quantity-eligibility'
    with patch.object(sys, 'path', [str(module_dir), *sys.path]):
        import multi_source
        from quantity_contract import scope_identity

    fixture_scope = scope_identity(PLAN_TEMPLATE['binding'])
    with TemporaryDirectory() as directory, patch.object(multi_source, 'AUTHORITY_DIR', Path(directory)):
        def authorize(plan, registry):
            if (plan['schema_version'] != '0.3' or plan['object_id'] != PLAN_TEMPLATE['object_id']
                    or scope_identity(plan['binding']) != fixture_scope
                    or not isinstance(registry, list)
                    or any(scope_identity(row['scope']) != fixture_scope for row in registry)):
                raise ValueError('Test receipt requires the synthetic fixture and its own inventory')
            plan_hash = multi_source.digest({k: v for k, v in plan.items() if k != 'content_hash'})
            if plan.get('content_hash') != plan_hash:
                raise ValueError('Test receipt requires the exact sealed plan')
            receipt = dict(plan_sha256=plan_hash, registry_sha256=multi_source.digest(registry),
                           status='approved_for_design_net', source='synthetic-test-only-operator')
            (Path(directory) / (plan_hash + '.json')).write_text(json.dumps(receipt), encoding='utf-8')

        yield authorize
