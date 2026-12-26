import hashlib
import json
import sys
import tempfile
import unittest
from decimal import localcontext, ROUND_UP
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from route_intervals import load_region


class PortableSummary(unittest.TestCase):
    def area(self,n):
        with tempfile.TemporaryDirectory() as tmp,localcontext() as ctx:
            ctx.prec=n
            if n!=28:
                ctx.rounding=ROUND_UP
            path=Path(tmp)/"region.json"
            raw=json.dumps(dict(id="s",ring=[[0,0],[1.13,0],[1.13,2.21],[0,2.21]])).encode()
            path.write_bytes(raw)
            spec=dict(id="sample",version="a",kind="platform",basis="candidate",
                      boundary=dict(source=dict(path=path.name,sha256=hashlib.sha256(raw).hexdigest()),
                                    vertices_path=["ring"],snapshot_path=["id"]))
            area=load_region(path.parent,spec,dict(snapshot="s"),[0,0,4,4])[0]["area_m2"]
            self.assertEqual(ctx.prec,n)
            return area

    def test_aggregate_context(self):
        self.assertEqual(self.area(160),self.area(28))

    def test_process_context(self):
        self.assertEqual(self.area(15),self.area(28))
