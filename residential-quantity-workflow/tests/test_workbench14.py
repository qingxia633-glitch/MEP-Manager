import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import unittest
import trial_app as app
from socket_budget import key_of


class RevisionIdentity(unittest.TestCase):
    def setUp(self):
        self.d=dict(action='apply_change',revision='x',proof='preview',edit=dict(op='undo'))
        self.entry=dict(version='r',preview='preview',operation=key_of(['x','preview',self.d['edit']]))

    def test_acknowledge_only_same_change(self):
        self.assertTrue(app.is_retry(self.d,self.entry,'r'))

    def test_stale_or_different_context(self):
        for field,value in [('action','preview_change'),('revision','prior'),('proof','new'),('edit',dict(op='redo'))]:
            self.assertFalse(app.is_retry(dict(self.d,**{field:value}),self.entry,'r'))
        self.assertFalse(app.is_retry(self.d,self.entry,'next'))
        self.assertFalse(app.is_retry(self.d,{},'r'))

    def test_document_controls(self):
        html=app.page_bytes().decode()
        for phrase in ('原人工量','长度定位','工程核量','沿回路','迁入V13','V1.4'):
            self.assertIn(phrase,html[:html.index(phrase)+len(phrase)])
