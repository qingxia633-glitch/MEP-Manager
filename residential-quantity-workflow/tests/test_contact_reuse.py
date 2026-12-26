import sys
import unittest
from decimal import localcontext
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import contact_reuse as memo


class ContactReplay(unittest.TestCase):
    def setUp(self):
        self.survey = dict(snapshot="one",geometry_definitions={"x":{"h":"1"}})
        self.edges = {"A":dict(owner="model", v=[[0,0],[1,1]])}
        self.devices = {"B":dict(parent_path=[], h="B")}
        self.calls = 0
        self.scope = ("manifest", "west", "4")

    def geometry(self, edges, devices, definitions, **opts):
        self.calls += 1
        return {"contacts":[[edges, devices, definitions, opts]]}

    def replay(self, arcs=True):
        return memo.lookup(self.geometry, self.survey, self.edges, self.devices, arcs)

    def test_scope_ends(self):
        with memo.request(self.scope):
            a = self.replay()
            self.assertEqual(self.replay(),a)
        with memo.request(self.scope):
            self.assertEqual(self.replay(),a)
        self.assertEqual(self.calls,2)

    def test_disabled_including_children(self):
        with memo.request(self.scope,False):
            a = self.replay()
            with memo.request(("other","east","5")):
                self.assertEqual(a,self.replay())
                self.replay()
        self.assertEqual(self.calls,3)

    def test_no_shared_result(self):
        with memo.request(self.scope):
            self.replay()["contacts"][0][3].clear()
            self.replay()["contacts"].clear()
            self.assertTrue(self.replay()["contacts"][0][3]["discover_arcs"])
        self.assertEqual(self.calls,1)

    def test_foreign_dwelling_floor_or_manifest(self):
        with memo.request(self.scope):
            self.replay()
            for scope in [("manifest","east","4"), ("manifest","west","5"), ("other","west","4")]:
                with memo.request(scope):
                    self.replay()
            self.replay()
        self.assertEqual(self.calls,4)

    def test_source_and_config(self):
        with memo.request(self.scope):
            self.replay()
            self.survey["snapshot"]="other"
            self.replay()
            self.replay(False)
            self.survey["geometry_definitions"]["x"]["h"]="2"
            self.replay()
            self.edges["A"]["owner"]="other"
            self.replay()
            self.devices["B"]["parent_path"].append("I")
            self.replay()
        self.assertEqual(self.calls,6)

    def test_coordinates_and_types(self):
        with memo.request(self.scope):
            for x in (1,1.0,True,"1",-0.0,0.0):
                self.edges["A"]["v"][0][0]=x
                self.replay()
        self.assertEqual(self.calls,6)

    def test_precision(self):
        with memo.request(self.scope):
            self.replay()
            with localcontext() as ctx:
                ctx.prec += 1
                self.replay()
        self.assertEqual(self.calls,2)

    def test_clear_after_error(self):
        with self.assertRaises(RuntimeError):
            with memo.request(self.scope):
                self.replay()
                raise RuntimeError
        with memo.request(self.scope):
            self.replay()
        self.assertEqual(self.calls,2)

    def test_never_store_failed_computation(self):
        def bad(*args,**kwargs):
            self.calls += 1
            raise ValueError("missing witness")
        with memo.request(self.scope):
            for _ in range(2):
                with self.assertRaises(ValueError):
                    memo.lookup(bad,self.survey,self.edges,self.devices,True)
        self.assertEqual(self.calls,2)

    def test_outside_workflow(self):
        self.replay()
        self.replay()
        self.assertEqual(self.calls,2)

    def test_removed_definition(self):
        with memo.request(self.scope):
            self.replay()
            del self.survey["geometry_definitions"]
            with self.assertRaises(KeyError):
                self.replay()

    def test_distinct_implementations(self):
        with memo.request(self.scope):
            self.replay()
            self.assertIsNone(memo.lookup(lambda *a,**k:None,self.survey,self.edges,self.devices,True))

    def test_unsupported_input(self):
        self.survey["extra"]=object()
        with memo.request(self.scope):
            self.replay()
            self.replay()
        self.assertEqual(self.calls,2)

    def test_copied_context_after_exit(self):
        from contextvars import copy_context
        for error in (False,True):
            self.calls = 0
            try:
                with memo.request(self.scope):
                    saved = copy_context()
                    self.replay()
                    if error:
                        raise ValueError("intentional")
            except ValueError:
                pass
            def next_request():
                with memo.request(self.scope):
                    self.replay()
                    self.replay()
            saved.run(next_request)
            saved.run(next_request)
            self.assertEqual(self.calls,3)

    def test_nested_entry_has_private_table(self):
        with memo.request(self.scope):
            self.replay()
            with memo.request(self.scope):
                self.replay()
            self.replay()
        self.assertEqual(self.calls,2)

    def test_copied_context_does_not_reopen_table(self):
        from contextvars import copy_context
        with memo.request(self.scope):
            saved = copy_context()
        saved.run(self.replay)
        saved.run(self.replay)
        self.assertEqual(self.calls,2)
