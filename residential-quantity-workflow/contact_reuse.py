"""Bounded contact replay for one synchronous residential request.

Only endpoint geometry and parsed datum tables are shared. All source reads, authority checks,
selection, conflict handling, quantities and reports still run. A miss or an
unrepresentable input follows the original path. Never load serialized input.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from decimal import getcontext
from hashlib import sha256
import marshal


_current = ContextVar("residential_contacts", default=None)


@contextmanager
def request(scope, enabled=True):
    # Even identical nested entry points are separate requests. A parent can
    # disable reuse for the entire call tree, including history replay.
    current = _current.get()
    table = {} if enabled and (not current or current[1] is not None) else None
    state = [scope, table]
    token = _current.set(state)
    try:
        yield
    finally:
        if table is not None:
            table.clear()
        state.clear()  # Invalidate copies retained by a child context on either exit.
        _current.reset(token)


def lookup(compute, survey, edges, devices, discover_arcs):
    def fresh():
        return compute(list(edges.values()), list(devices.values()),
                       survey["geometry_definitions"], discover_arcs=discover_arcs)

    current = _current.get()
    if not current or current[1] is None:
        return fresh()
    scope, table = current
    ctx = getcontext()
    arithmetic = (ctx.prec, ctx.rounding, ctx.Emin, ctx.Emax, ctx.capitals, ctx.clamp,
                  sorted(k.__name__ for k, v in ctx.traps.items() if v))
    try:
        # Typed binary encoding without reference IDs. Retain input order, drawing,
        # placement, flags, owner, vertex types, finite bulges and source witness data.
        raw = marshal.dumps(("endpoint_contacts/v1", scope, arithmetic, survey,
                             edges, devices, discover_arcs), 2)
    except (ValueError, TypeError, OverflowError, RecursionError):
        return fresh()
    key = compute, sha256(raw).digest()
    if key in table:
        return deepcopy(table[key])
    result = fresh()
    if len(table) - int("datum" in table) < 8:
        table[key] = deepcopy(result)
    return result


def datum_index(parse, source, keys):
    """Only the parser output. Every call reads and hashes the actual pinned source first."""
    current = _current.get()
    if not current or current[1] is None:
        return parse(source, keys)
    scope, table = current
    ctx = getcontext()
    arithmetic = (ctx.prec,ctx.rounding,ctx.Emin,ctx.Emax,ctx.capitals,ctx.clamp,
                  sorted(k.__name__ for k,v in ctx.traps.items() if v))
    try:
        key = (parse,sha256(source).digest(),marshal.dumps((scope,arithmetic,keys),2))
    except (TypeError,ValueError,OverflowError,RecursionError):
        return parse(source, keys)
    indexes = table.setdefault("datum",{})
    if key not in indexes:
        value = parse(source,keys)
        if len(indexes)<4:
            indexes[key] = marshal.dumps(value,2)
        return value
    # Private immutable bytes produced above, never accept a serialized index from callers.
    return marshal.loads(indexes[key])
