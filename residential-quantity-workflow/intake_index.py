"""Short-lived read-only evidence indexes. See INTAKE-FLOOR.md."""
from collections import defaultdict
from contextlib import contextmanager, ExitStack
from contextvars import ContextVar
from time import perf_counter

# Only guarded entry points may launch Python spawn workers.
parallel = False
_current = ContextVar('survey', default=None)


@contextmanager
def survey(progress, cancel):
    state = dict(progress=progress, cancel=cancel, stages=defaultdict(float), index={},
                 start=perf_counter(), name='dispatch')
    token = _current.set(state)
    try:
        with ExitStack() as stack:
            state['stack']=stack
            yield state['stages']
    finally:
        _current.reset(token)


def pool():
    """Only in an active desktop survey with a guarded entry point."""
    import multiprocessing
    from concurrent.futures import ProcessPoolExecutor
    import gc
    state=_current.get()
    if 'pool' not in state:
        executor=ProcessPoolExecutor(max_workers=4,mp_context=multiprocessing.get_context("spawn"),
                                     initializer=gc.set_threshold,initargs=(50000,10,10))
        state['pool']=state['stack'].enter_context(executor)
    return state['pool']


def native_rows(name,db,sheet,view,read):
    """Same input, same model owner and same transform. Consumers can annotate their own copy."""
    from copy import deepcopy
    from project_registration import _matrix
    cache=index()
    if cache is None:
        yield from read(db,sheet,view)
        return
    key=(name,db,sheet['sheet'],sheet['source'],tuple(map(tuple,sheet['frame']['boundary'])),
         tuple(map(tuple,_matrix(view['frame']))))
    if key not in cache:
        cache[key]=tuple(read(db,sheet,view))
    yield from deepcopy(cache[key])


def index():
    state = _current.get()
    return state['index'] if state else None


def check():
    state = _current.get()
    if state and state['cancel'] and state['cancel'].is_set():
        raise ValueError('已取消')


@contextmanager
def stage(name, message=None):
    """Partition elapsed time. Nested phases do not double-count their caller."""
    state = _current.get()
    if state is None:
        yield
        return

    def switch(label):
        now = perf_counter()
        state['stages'][state['name']] += now-state['start']
        state.update(name=label, start=now)

    previous = state['name']
    check()
    switch(name)
    try:
        if message:
            state['progress'](message)
        yield
    finally:
        switch(previous)
