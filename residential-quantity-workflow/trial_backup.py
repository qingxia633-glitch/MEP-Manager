"""V1.2 local backup. Package builder calls seal once on a clean installation.

Contract: back up both project stores with all revision and draft files. The archive
cannot supply code. Re-create only as a fresh sibling using this installation's
pinned program. Practice takes only the packaged sample. Exports outside the stores
are separate deliverables. ZIP checks detect changes, not provenance or approval.
Invariant: never replace an existing directory, copy links or execute a backup.
Failure: cancellation, drift, redirection, bad hashes or names abort before publish.
Acceptance: tests/test_trial_backup.py exercises dispatch and synthetic bundles.
"""
import hashlib
import json
from pathlib import Path
import re
import secrets
import shutil
import threading
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile

from delivery_integrity import publish
from socket_budget import require

STORES = ('工作资料', '我的项目')
PROGRAM = ('app', 'project-evidence-discovery', 'local-spatial-registration',
           'quantity-eligibility', 'regional-device-inventory', 'geometry-connection',
           'model-core', 'project-drawing-registry', 'evidence_identity.py',
           '启动算量.cmd', '中文使用说明.txt', '先看这里.html', '核量示例.png')
SEED = '原始样例'
SNAPSHOTS = '项目备份'
ARCHIVE = '项目数据.zip'
MANIFEST = '内容清单.json'


def _check(cancel):
    require(not cancel.is_set(), '已取消，本次未保存新副本')


def _plain(path):
    require(not path.is_symlink() and not path.is_junction() and path.resolve() == path.absolute(),
            '位置已重定向，请在原始本机目录操作')
    if path.exists():
        require(path.is_dir() or (path.is_file() and path.stat().st_nlink == 1),
                '发现非独立文件，请先核查项目目录')
    return path


def _part(name):
    require(name not in ('', '.', '..') and not name.endswith((' ', '.'))
            and not re.search(r'[\\/:*?"<>|\x00-\x1f]', name)
            and not re.fullmatch(r'CON|AUX|NUL|PRN|CONIN\$|CONOUT\$|(?:LPT|COM)[1-9¹²³]',
                                 name.split('.')[0].rstrip(), re.I), '副本中的文件名不受支持')


def _tree(root, names, cancel):
    def visit(p):
        _check(cancel)
        _part(p.name)
        _plain(p)
        if p.is_file():
            yield p.relative_to(root).as_posix(), p
        else:
            yield p.relative_to(root).as_posix()+'/', None
            for q in sorted(p.iterdir()):
                yield from visit(q)

    for name in names:
        path = _plain(root/name)
        if path.exists():
            yield from visit(path)


def _stream(src, cancel, dest=None):
    h = hashlib.sha256()
    while chunk := src.read(1024*1024):
        _check(cancel)
        h.update(chunk)
        if dest is not None:
            dest.write(chunk)
    return h.hexdigest()


def _digest(p, cancel):
    with _plain(p).open('rb') as f:
        return _stream(f, cancel)


def _snapshot(root, names, cancel):
    return {name: _digest(p, cancel) if p else None for name,p in _tree(root, names, cancel)}


def _write(base, target, names, cancel, program):
    files = {}
    archive = target/ARCHIVE
    with ZipFile(archive, 'x', ZIP_DEFLATED, compresslevel=1) as z:
        for name,p in _tree(base, names, cancel):
            if p is None:
                z.mkdir(name)
                files[name] = None
            else:
                with p.open('rb') as src, z.open(name, 'w', force_zip64=True) as dst:
                    files[name] = _stream(src, cancel, dst)
    require(any(n.endswith('/project-card.json') for n in files), '没有可用的已保存项目')
    require(files == _snapshot(base, names, cancel), '备份时项目有变化，请关闭其他窗口再重试')
    data = dict(version=1, archive=_digest(archive, cancel), files=files, program=program)
    (target/MANIFEST).write_text(json.dumps(data, ensure_ascii=False), encoding='utf8')


def seal(bundle):
    """Build only, never dispatched. Input must be the clean pre-delivery package."""
    base = _plain(Path(bundle))
    require(not (base/STORES[1]).exists() and not (base/SNAPSHOTS).exists(),
            '请仅在首次发布前封存干净样例')
    cancel = threading.Event()
    program = _snapshot(base, PROGRAM, cancel)
    require(program.get('启动算量.cmd') and program.get('app/trial_app.py'), '缺少启动程序')
    with publish(base/SEED) as target:
        _write(base, target, STORES[:1], cancel, program)


def _manifest(folder):
    _plain(folder)
    data = json.loads(_plain(folder/MANIFEST).read_bytes())
    require(isinstance(data, dict) and data.get('version') == 1
            and isinstance(data.get('files'), dict) and isinstance(data.get('program'), dict)
            and isinstance(data.get('archive'), str), '副本版本不兼容或清单损坏')
    return data


def _extract(folder, data, stage, names, cancel):
    archive = _plain(folder/ARCHIVE)
    require(_digest(archive, cancel) == data['archive'], '副本不完整或内容发生变化，请换一份备份')
    with ZipFile(archive) as z:
        inventory = z.namelist()
        require(len(set(n.casefold() for n in inventory)) == len(inventory)
                and set(inventory) == set(data['files'])
                and any(n.endswith('/project-card.json') for n in inventory), '备份文件清单存在缺项或重名')
        for info in z.infolist():
            _check(cancel)
            parts = info.filename.removesuffix('/').split('/')
            require(parts[0] in names and (len(parts)>1 or info.is_dir()), '项目副本包含无关目录')
            for part in parts:
                _part(part)
            path = stage.joinpath(*parts)
            if info.is_dir():
                path.mkdir()
            else:
                with z.open(info) as src, path.open('xb') as dst:
                    result = _stream(src, cancel, dst)
                require(result == data['files'][info.filename], '备份文件校验失败')
    require(_snapshot(stage, names, cancel) == data['files'], '恢复内容与备份不同，未保存')


def dispatch(bundle, d, progress, cancel):
    base = _plain(Path(bundle))
    store = _plain(base/SNAPSHOTS)
    action = d['action']
    seed = _plain(base/SEED)
    if action == 'backup_list':
        rows = []
        for p in store.iterdir() if store.is_dir() else ():
            if not re.fullmatch('[a-f0-9]{16}',p.name):
                continue
            f = _plain(_plain(p)/ARCHIVE)
            if f.is_file():
                rows.append(dict(key=p.name,time=f.stat().st_mtime,bytes=f.stat().st_size))
        return dict(rows=sorted(rows,key=lambda r:-r['time']), practice=(seed/MANIFEST).is_file())
    require(action in ('practice','backup','restore_backup','migrate_v13'), '请选择备份、练习或恢复')
    progress('核对本机程序和原始样例')
    _check(cancel)
    original = _manifest(seed)
    program = _snapshot(base, PROGRAM, cancel)
    require(program == original['program'] and program.get('启动算量.cmd') and program.get('app/trial_app.py'),
            '配套程序已变化，请使用同版本完整试用包')
    if action == 'backup':
        progress('备份本机项目、原始资料和修改历史')
        target = store/secrets.token_hex(8)
        with publish(target) as stage:
            _write(base, stage, STORES, cancel, program)
            _check(cancel)
        archive = target/ARCHIVE
        return dict(key=target.name,path=str(archive),bytes=archive.stat().st_size)
    require(d.get('confirm') is True, '请确认建立独立副本')
    practice = action == 'practice'
    source, manifest = seed, original
    migrate = action=='migrate_v13'
    if migrate:
        # Only the two archive files deliberately copied into this installation.
        source=_plain(base/'迁入V13')
        manifest=_manifest(source)
        require(manifest['program'].get('app/trial_app.py') in {
                '322b566264da027bab59653802e408d85e97e5b9aff0ca9158c9270cfbb9e33b',
                'b72feb3502ebc51e2715aca77ba23bcd70bd3a863f1710b444d7914adb56d2af',
                '831cbb00a3a819a76174a92079f69e470fe9b6614afc19305f579fe4f0ccc8be'},
                '需要 V1.3、V1.4 或 V1.4.1 原版备份。旧程序和脚本不会在这里运行。')
    elif not practice:
        key = d.get('key')
        require(isinstance(key, str) and re.fullmatch('[a-f0-9]{16}',key), '请选择本机备份')
        source = store/key
        manifest = _manifest(source)
        require(program == manifest['program'], '备份所用程序版本不符，请用原版恢复')
    progress('正在创建独立练习目录' if practice else '正在校验备份，恢复到新目录')
    target = base.parent/(('练习副本-' if practice else '恢复副本-')+secrets.token_hex(8))
    with publish(target) as stage:
        try:
            _extract(source, manifest, stage, STORES[:1] if practice else STORES, cancel)
        except (BadZipFile, RuntimeError, NotImplementedError) as err:
            raise ValueError('副本损坏，未恢复，请换一份备份') from err
        if migrate:
            from trial_app import verify_migration
            verify_migration(base,stage,progress,cancel)
        for name,p in _tree(base, PROGRAM, cancel):
            if p is None:
                (stage/name).mkdir()
            else:
                shutil.copyfile(p,stage/name)
        require(_snapshot(stage, PROGRAM, cancel) == program, '程序校验未通过')
        (stage/SEED).mkdir()
        for file,expected in ((ARCHIVE,original['archive']),(MANIFEST,_digest(seed/MANIFEST,cancel))):
            with _plain(seed/file).open('rb') as src, (stage/SEED/file).open('xb') as dst:
                require(_stream(src,cancel,dst)==expected, '原始样例不完整，请检查安装目录')
        _check(cancel)
    return dict(path=str(target),launch=str(target/'启动算量.cmd'))