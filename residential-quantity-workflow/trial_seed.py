"""Read-through sample accelerator. See TRIAL13.md.

Only the offline launcher pins a pack made after source replay. A modified card,
program, decision, receipt or environment is a miss. Personal edits are never
read from this cache. A cold project cannot become eligible through this module.
"""
import gzip
import hashlib
import json
from pathlib import Path
import platform
import sys


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def environment(base):
    node=Path(sys.executable).parent.parent/'node'
    files=[Path(sys.executable),node/'bin/node.exe',node/'node_modules/@oai/artifact-tool/package.json']
    program = {str(p.relative_to(base)):digest(p)
               for root in ('app','project-evidence-discovery','local-spatial-registration',
                            'quantity-eligibility','regional-device-inventory','geometry-connection',
                            'model-core','project-drawing-registry') for p in (base/root).rglob('*')
               if p.suffix in ('.py','.mjs','.js','.html','.cjs','.css')}
    # Root-level shared identity helpers are also shipped in practice and restored copies.
    program.update({p.name:digest(p) for p in base.glob('*.py')})
    return dict(python=platform.python_version(),program=program,deps=list(map(digest,files)))


def read(base, pin):
    path=base/'app/scene.gz'
    if not pin:
        return {}
    try:
        data=path.read_bytes()
        if hashlib.sha256(data).hexdigest()==pin:
            value=json.loads(gzip.decompress(data))
            if value['environment']==environment(base):
                return value
    except (OSError, ValueError, KeyError):
        pass
    return {}


def matches(seed,key,spec,record):
    return bool(seed) and seed['versions'].get(key)==[spec,record]
