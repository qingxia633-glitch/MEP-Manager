import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_project_rules import decision, rules
from test_conduit_sections import citation, event
from conduit_sections import _four_core


def rule():
    return dict(decision("5A"), material=["PC","25"], exceptions=["special","shared","prior"])


class Four(unittest.TestCase):
    def setUp(self):
        ident = dict(handle="1",owner="2")
        self.mark = dict(marker="C",attrib="D",raw="4",value=4,target=ident,interval=[0,1],
                         backlink=[[1001,"KeyOwnWireId"],[1000,"KeyOwnWireId"],[1005,"1"]])
        self.row = dict(identity=ident,visible_marks=[self.mark],count_basis="direct",
                        count_evidence=dict(preferred=4,alternative=None,observed=[4],raw=4,
                            basis="native_bound_annotation",marks=[
                            dict(marker="C",attrib="D",target="1",value=4,owner="C",raw_binding=[
                                dict(code=1000,v="KeyOwnWireId"),dict(code=1005,v="1")])]))
        self.clauses = [citation(text,mode,"pending",source=h) for h,mode,text in [
            ("9","branch","7.8 普通照明分支回路2～3根线穿PC20管，4～6根PC25管；应急照明分支回路2～3根穿SC15管。"),
            ("8","system","BV-3x2.5-RPE20-WC CC"),("7","native","SC15"),("6","table","PC20")]]
        self.clauses[1]["method"]="CC/WC"

    def review(self,**kw):
        return _four_core(event(**kw),self.row,self.clauses,"BV-3x2.5-RPE20-WC CC")

    def test_one_pipe(self):
        self.assertEqual(self.review()[0],"PC25")
        self.clauses.reverse()
        self.assertEqual(self.review()[0],"PC25")

    def test_scope(self):
        r=rule()
        for status in ("reviewed","withdrawn","research"):
            records=[dict(r,status=status)]
            self.assertEqual(bool(rules.resolve(records,rules.fingerprint(records),r["target"])),status=="reviewed")
        for change in (dict(material=["PC","20"]),dict(target=dict(r["target"],component="drop"))):
            items=[dict(r,**change)]
            with self.assertRaises(ValueError):
                rules.index(items,rules.fingerprint(items))

    def test_local(self):
        self.clauses.append(citation())
        self.assertIsNone(self.review()[0])

    def test_wrong_target(self):
        self.mark["target"]=dict(handle="5")
        self.assertIsNone(self.review()[0])

    def test_partial(self):
        self.mark["interval"]=[0,0.5]
        self.assertIsNone(self.review()[0])

    def test_ambiguous(self):
        self.row["visible_marks"].append(self.mark)
        self.assertIsNone(self.review()[0])

    def test_direction(self):
        self.mark["backlink"][-1][-1]="2"
        self.assertIsNone(self.review()[0])

    def test_raw(self):
        ev=self.row["count_evidence"]
        for k,v in (("raw",2),("basis","other")):
            self.row["count_evidence"]=dict(ev,**{k:v})
            self.assertIsNone(self.review()[0])
        self.row["count_evidence"]=ev
        ev["marks"][0]["raw_binding"][1]["v"]="2"
        self.assertIsNone(self.review()[0])

    def test_grade(self):
        for k,v in (("size","4"),("n",3),("kind","drop"),("owner","A")):
            self.assertIsNone(self.review(**{k:v})[0])

    def test_scope_change(self):
        for k,v in (("status","conflict"),("method","WC"),("interval",["0","1/2"]),
                    ("system","emergency"),("text","PC25")):
            old=self.clauses[0]
            self.clauses[0]=dict(old,**{k:v})
            self.assertIsNone(self.review()[0])
            self.clauses[0]=old

    def test_nested(self):
        d=dict(identity=dict(handle="A"),witnesses=dict(line_members=[
            dict(member_path=["A","B","C"],definition="D",transforms=[dict(handle="A",definition="E")])]))
        self.assertEqual(rules.device_roles(d),set("ABCDE"))
