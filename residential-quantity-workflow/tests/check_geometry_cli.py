"""Run against a reviewed pre-selection trial. All mutations are private copies."""
from pathlib import Path
import json
import shutil
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from delivery_integrity import MANIFEST,seal,reviewed_package


def verify(source,receipt,choice):
    reviewed_package(source,receipt)
    names=set(json.loads((source/MANIFEST).read_bytes()))
    with tempfile.TemporaryDirectory() as temp:
        for variant in ('baseline','native','design'):
            trial=Path(temp)/variant
            trial.mkdir()
            for k in names:
                shutil.copyfile(source/k,trial/k)
            if variant!='baseline':
                p=trial/'space.json'
                data=json.loads(p.read_bytes())
                event=next(e for e in data['events'] if e['kind']=='horizontal')
                if variant=='native':
                    event['native'][0][0]+=1
                else:
                    event['design']['m']=str(int(float(event['design']['m']))+1)
                p.write_text(json.dumps(data,ensure_ascii=False),encoding='utf8')
            pin=seal(trial,names)
            reviewed_package(trial,pin)
            out=trial.with_suffix('.json')
            cmd=[sys.executable,'-B','-X','utf8',str(ROOT/'review_equipment.py'),
                 '--source',str(trial),'--receipt',pin,'--reviewer','independent',
                 '--basis','isolated geometry regression','--select',str(choice),'--output',str(out)]
            r=subprocess.run(cmd,capture_output=True)
            print(variant,r.returncode,out.exists(),r.stderr.decode('utf8','replace')[-180:])
            positive=variant=='baseline'
            if r.returncode!=(0 if positive else 2) or out.exists()!=positive:
                raise RuntimeError(variant)


if __name__=='__main__':
    verify(Path(sys.argv[1]),sys.argv[2],int(sys.argv[3]))
