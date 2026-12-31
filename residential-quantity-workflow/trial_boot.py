"""V1.6A.1 desktop entry. Install a *copy* in the caller's profile, never change the ACL."""
from pathlib import Path
import hashlib
import os
import secrets
import sys
import subprocess
import zipfile
import json


def sha(src):
    with src.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def plain(p):
    if p.is_symlink() or p.is_junction() or p.resolve()!=p.absolute():
        raise ValueError('个人目录已重定向，请使用未链接的本地资料目录')
    return p


def bootstrap(package, pin, parent, fresh=False):
    if len(pin)!=64 or sha(package)!=pin:
        raise ValueError('发行文件不完整或版本不同，请重新取得同版软件。个人数据未覆盖')
    plain(parent).mkdir(exist_ok=True,parents=True)
    with zipfile.ZipFile(package) as z:
        items = z.infolist()
        if not items or len({i.filename.casefold() for i in items})!=len(items):
            raise ValueError('本版文件目录不完整')
        for i in items:
            if i.filename != i.orig_filename or any(n in ('','.','..') or ':' in n or '\\' in n for n in i.filename.split('/')):
                raise ValueError('发行路径有误')
        dest = plain(parent/(('重建-'+secrets.token_hex(6)) if fresh else '我的核量台-'+pin[:12]))
        if not dest.exists():
            # Create using normal inheritance under the current user, never move a sandbox temp.
            stage=parent/('正在准备-'+secrets.token_hex(8))
            stage.mkdir()
            for i in items:
                path=stage/i.filename
                path.parent.mkdir(exist_ok=True,parents=True)
                with path.open('xb') as f:
                    f.write(z.read(i))
            (stage/'发行版本.txt').write_text(pin,'ascii')
            stage.rename(dest)
        if plain(dest/'发行版本.txt').read_text('ascii')!=pin:
            raise ValueError('版本不兼容，请另建样例副本')
        hashes=json.loads(z.read('发行校验.json')) if '发行校验.json' in z.namelist() else {}
        def verify(i):
            p=plain(dest/i.filename)
            expected=hashes.get(i.filename) or hashlib.sha256(z.read(i)).hexdigest()
            if expected!=sha(p):
                raise ValueError('配套程序或样例原件已变化，请另建副本。个人历史仍保留')
        # Verify every immutable member. Do not share the mutable project tree.
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=4) as workers:
            list(workers.map(verify, (i for i in items if not i.filename.startswith('工作资料/'))))
        import tempfile
        with tempfile.NamedTemporaryFile(dir=dest) as probe:
            probe.write(b'V1.4.1')
            probe.flush()
        return dest


def hint(e):
    if isinstance(e,zipfile.BadZipFile):
        return '发行包格式损坏，请重新获取原版'
    if isinstance(e,PermissionError):
        return '没有读写权限或文件被占用。请关闭占用程序，或另建样例副本'
    if isinstance(e,FileNotFoundError):
        return '缺少发行文件或本机组件，请检查配套文件'
    if isinstance(e,ValueError):
        return str(e)
    return '准备未完成，请核查磁盘空间与本机配套组件'


def main():
    import ctypes
    ask=ctypes.windll.user32.MessageBoxW
    package=Path(__file__).resolve().with_name('核量台.zip')
    base=Path(os.environ['LOCALAPPDATA'])/'MEP-Manager'/'住宅强电V1.6A.1'
    if os.getenv('CAD4_AUTOTEST')=='1' and os.getenv('CAD4_TEST_HOME'):
        base=Path(os.environ['CAD4_TEST_HOME']).absolute()
    if os.getenv('CAD4_FROZEN'):
        actor,mode=os.getenv('CAD4_ACTOR'),os.environ['CAD4_FROZEN']
        if actor not in ('预算员','模拟员') or mode not in ('K0','K1'):
            raise ValueError('请使用已封存的演练入口')
        base=base/'隔离演练'/actor/mode
    fresh='--fresh' in sys.argv
    print('住宅强电核量台  V1.6A.1\n正在自检  ·  本机组件、样例原件、个人目录…',flush=True)
    while True:
        try:
            dest=bootstrap(package,sys.argv[1],base,fresh)
            print('✓ 程序校验通过  ✓ 个人目录可读写\n'+str(dest),flush=True)
            return subprocess.call(['cmd.exe','/d','/c','启动算量.cmd'],cwd=dest)
        except Exception as e:
            msg=hint(e)+'\n'+str(getattr(e,'filename','') or '')
            print(msg)
            if os.getenv('CAD4_AUTOTEST')=='1':
                return 1
            if fresh or ask(None,msg+'\n是否另建全新样例？原有目录保留。','启动自检',0x34)!=6:
                if fresh:
                    ask(None,msg,'启动自检',0x10)
                return 1
            fresh=True


if __name__=='__main__':
    sys.exit(main())
