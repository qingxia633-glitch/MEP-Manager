import sys
from concurrent.futures import ThreadPoolExecutor
from decimal import localcontext
from pathlib import Path
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import contact_reuse as cache


class Replay(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.ctx = ("electrical","west","4")
        self.keys = ["A1","B3"]

    def parse(self,source,keys):
        self.calls.append(keys)
        if not source:
            raise ValueError
        return (dict.fromkeys(keys,source),{"frames":[1,2]})

    def read(self,b=b"1",k=None):
        return cache.datum_index(self.parse,b,k or self.keys)

    def test_copy(self):
        with cache.request(self.ctx):
            self.read()[1]["frames"].clear()
            self.assertEqual(self.read()[1]["frames"],[1,2])
        self.assertEqual(len(self.calls),1)

    def test_misses(self):
        with cache.request(self.ctx):
            self.read()
            self.read(b"2")
            self.read(k=self.keys[::-1])
            with localcontext() as context:
                context.prec+=8
                self.read()
        self.assertEqual(len(self.calls),4)

    def test_nested(self):
        with cache.request(self.ctx):
            self.read()
            for scope in (self.ctx,("B","east","6")):
                with cache.request(scope):
                    self.read()
            self.read()
        self.assertEqual(len(self.calls),3)

    def test_closed(self):
        for enabled in (True,False):
            with cache.request(self.ctx,enabled):
                self.read()
                self.read()
        self.read()
        self.assertEqual(len(self.calls),4)

    def test_failure(self):
        with self.assertRaises(ValueError), cache.request(self.ctx):
            self.read()
            self.read(b"")
        self.read()
        self.assertEqual(len(self.calls),3)

    def test_parallel(self):
        def repeated(i):
            with cache.request(self.ctx):
                return self.read()==self.read()
        with ThreadPoolExecutor(3) as pool:
            self.assertTrue(all(pool.map(repeated,range(8))))
        self.assertEqual(len(self.calls),8)
