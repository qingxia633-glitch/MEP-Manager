"""Require human review when a mapped historical assertion or its local helpers change."""
import ast
import hashlib
import inspect
import json
from pathlib import Path
import textwrap
import unittest
from collections import defaultdict


def fingerprint(cls, method):
    pending = [method]
    for name in ('setUp', 'tearDown'):
        if name in vars(cls):
            pending.append(name)
    bodies = {}
    while pending:
        name = pending.pop()
        if name in bodies:
            continue
        source = textwrap.dedent(inspect.getsource(getattr(cls, name)))
        tree = ast.parse(source)
        bodies[name] = ast.dump(tree, include_attributes=False)
        for node in ast.walk(tree):
            if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                    and node.value.id == 'self' and node.attr in vars(cls)
                    and inspect.isfunction(getattr(cls, node.attr))):
                pending.append(node.attr)
    return hashlib.sha256(json.dumps(bodies, sort_keys=True).encode()).hexdigest()


def implementation_name(method):
    if inspect.isfunction(method) or inspect.ismethod(method):
        return method.__module__ + '.' + method.__qualname__
    return type(method).__name__


def verify_mapping(originals, adapter, entries, case_type):
    methods = {name for name in vars(adapter) if name.startswith('test_')}
    if set(originals) != methods or set(entries) != methods:
        raise ValueError('Review required: historical and adapted test IDs differ')
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(case_type)
    discovered = defaultdict(list)
    for case in suite:
        discovered[case.id()].append(case)
    seen = set()
    implementations = set()
    for name in sorted(methods):
        cls, method = originals[name]
        source = Path(inspect.getfile(getattr(cls, method))).resolve()
        source_id = source.relative_to(Path(__file__).resolve().parents[1]).as_posix()
        source_id += '::' + cls.__name__ + '.' + method
        entry = entries[name]
        if (source_id != entry['original'] or source_id in seen
                or fingerprint(cls, method) != entry['reviewed_ast_sha256']):
            raise ValueError('Review required: original method or dependencies changed: ' + name)
        seen.add(source_id)

        test_id = f'{case_type.__module__}.{case_type.__qualname__}.{name}'
        expected = f'{adapter.__module__}.{adapter.__qualname__}.{name}'
        declared = vars(adapter)[name]
        matches = discovered[test_id]
        case = matches[0] if len(matches) == 1 else None
        actual = getattr(case if case is not None else case_type, name, None)
        if (case is None or case._testMethodName != name
                or not inspect.isfunction(declared) or implementation_name(declared) != expected
                or not inspect.ismethod(actual) or actual.__self__ is not case
                or actual.__func__ is not declared or declared in implementations):
            raise ValueError(f'Review required: {source_id} -> {test_id}: expected={expected}, '
                             f'actual={implementation_name(actual)}, declared={implementation_name(declared)}, '
                             f'discovered={len(matches)}')
        implementations.add(declared)
    return suite


def reviewed_entries():
    return json.loads(Path(__file__).with_name('adapter-map.json').read_text(encoding='utf-8'))
