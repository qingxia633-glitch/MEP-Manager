"""Workbench request isolation when a keyboard action overlaps a running operation."""
import json
from pathlib import Path
import subprocess
import sys
import unittest


class Polling(unittest.TestCase):
    def test_interleaved_export_and_preview(self):
        root = Path(__file__).resolve().parents[1]
        js = (root/'trial.html').read_text('utf8')
        block = js[js.index('async function api('):js.index('async function quit(')]
        # The server rejects a second job while busy. Its ID must never be
        # used for the export already being polled.
        program = """
let task, key='k', version='v', n=0, log=[]
const crypto={randomUUID:()=>String(++n)}
function waiting(){}
async function send(d){
  log.push([d.action,d.task])
  if(d.action==='review_export')return {busy:'exporting'}
  if(d.action==='status')return {done:d.task}
  throw new Error('occupied')
}
""" + block + """
;(async()=>{
 let exportJob=api('review_export')
 try {await api('preview_change')}catch(e){}
 const value=await exportJob
 console.log(JSON.stringify({value,log}))
})()
"""
        node=Path(sys.executable).resolve().parent.parent/'node/bin/node.exe'
        result=subprocess.check_output([str(node) if node.is_file() else 'node','-e',program])
        self.assertEqual(json.loads(result)['value'], '1')
