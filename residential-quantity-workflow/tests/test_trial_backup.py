"""Full-copy contract. Only synthetic project roots, never a live installation."""
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import trial_backup as backup


class CopyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.parent = Path(tmp.name).resolve()
        self.home = self.parent/'样例'
        self.sample = Path('工作资料')/('a'*16)
        self.personal = Path('我的项目')/('b'*16)
        (self.home/self.sample).mkdir(parents=True)
        (self.home/'app').mkdir()
        (self.home/'app/trial_app.py').write_bytes(b'code')
        (self.home/'启动算量.cmd').write_bytes(b'launcher')
        (self.home/self.sample/'project-card.json').write_bytes(b'{}')
        (self.home/self.sample/'history').mkdir()
        backup.seal(self.home)
        (self.home/self.personal/'inputs').mkdir(parents=True)
        (self.home/self.personal/'draft.json').write_bytes(b'personal')
        (self.home/self.sample/'history/state.json').write_bytes(b'edit')
        self.cancel = threading.Event()

    def action(self, name, **kwargs):
        return backup.dispatch(self.home, dict(action=name, **kwargs), lambda _: None, self.cancel)

    def test_previous_141_requires_separate_full_replay(self):
        import shutil,json
        a=self.action('backup')
        folder=self.home/'迁入V13'
        shutil.copytree(Path(a['path']).parent,folder)
        path=folder/backup.MANIFEST
        raw=json.loads(path.read_bytes())
        raw['program']['app/trial_app.py']='831cbb00a3a819a76174a92079f69e470fe9b6614afc19305f579fe4f0ccc8be'
        path.write_text(json.dumps(raw),encoding='utf8')
        with patch('trial_app.verify_migration',side_effect=ValueError('标高待复核')) as verify:
            with self.assertRaisesRegex(ValueError,'待复核'):self.action('migrate_v13',confirm=True)
            verify.assert_called_once()
        self.assertTrue(path.exists())

    def test_restore_is_independent_and_reusable(self):
        a = self.action('backup')
        rows = self.action('backup_list')['rows']
        self.assertEqual([r['key'] for r in rows], [a['key']])
        source = self.home/self.sample/'history/state.json'
        source.write_bytes(b'new')
        copy = Path(self.action('restore_backup',key=a['key'],confirm=True)['path'])
        self.assertEqual(copy.parent,self.parent)
        self.assertEqual((copy/self.sample/'history/state.json').read_bytes(), b'edit')
        self.assertEqual((copy/self.personal/'draft.json').read_bytes(), b'personal')
        self.assertTrue((copy/self.personal/'inputs').is_dir())
        self.assertEqual((copy/'app/trial_app.py').read_bytes(), b'code')
        self.assertEqual(source.read_bytes(),b'new')
        self.assertTrue(backup.dispatch(copy,dict(action='backup_list'),lambda _: None,self.cancel)['practice'])

    def test_clean_practice_does_not_copy_personal_or_current_changes(self):
        (self.home/'私人文件').write_bytes(b'personal')
        a = Path(self.action('practice',confirm=True)['path'])
        b = Path(self.action('practice',confirm=True)['path'])
        self.assertNotEqual(a,b)
        self.assertFalse((a/'私人文件').exists())
        self.assertFalse((a/self.personal).exists())
        self.assertFalse((a/self.sample/'history/state.json').exists())
        self.assertEqual((a/self.sample/'project-card.json').read_bytes(),b'{}')
        self.assertEqual((a/'启动算量.cmd').read_bytes(),b'launcher')

    def test_bad_archives_never_publish(self):
        a = self.action('backup')
        Path(a['path']).write_bytes(b'truncated')
        with self.assertRaises(ValueError):
            self.action('restore_backup',key=a['key'],confirm=True)
        self.assertEqual(list(self.parent.iterdir()),[self.home])

    def test_changed_code_or_invalid_request(self):
        with self.assertRaises(ValueError):
            self.action('practice',confirm=1)
        with self.assertRaises(ValueError):
            self.action('restore_backup',key='../invalid',confirm=True)
        (self.home/'app/trial_app.py').write_bytes(b'changed')
        with self.assertRaises(ValueError):
            self.action('practice',confirm=True)
        self.assertEqual(list(self.parent.iterdir()),[self.home])

    def test_cancel_no_visible_copies(self):
        for action in ('backup','practice'):
            with self.assertRaisesRegex(ValueError,'取消'):
                backup.dispatch(self.home,dict(action=action,confirm=True),lambda _: self.cancel.set(),self.cancel)
            self.cancel.clear()
        self.assertEqual(self.action('backup_list')['rows'],[])
        self.assertEqual(list(self.parent.iterdir()),[self.home])

    def test_repeated_name_never_overwrites(self):
        with patch.object(backup.secrets,'token_hex',return_value='f'*16):
            target = Path(self.action('practice',confirm=True)['path'])
            with self.assertRaises((ValueError,FileExistsError)):
                self.action('practice',confirm=True)
            self.assertEqual((target/'app/trial_app.py').read_bytes(), b'code')

    def test_prevent_sealing_user_state(self):
        with self.assertRaises((ValueError,FileExistsError)):
            backup.seal(self.home)

    def test_midstream_cancel_keeps_existing_snapshot(self):
        original = self.action('backup')
        def interrupt(src, cancel, dest=None):
            if dest is not None:
                cancel.set()
            return stream(src, cancel, dest)
        stream = backup._stream
        with patch.object(backup,'_stream',interrupt):
            with self.assertRaisesRegex(ValueError,'取消'):
                self.action('backup')
        self.cancel.clear()
        self.assertEqual([r['key'] for r in self.action('backup_list')['rows']], [original['key']])

    def test_source_changed_during_backup(self):
        snapshot = backup._snapshot
        def drift(root, names, cancel):
            if names == backup.STORES:
                (self.home/self.personal/'draft.json').write_bytes(b'later')
            return snapshot(root, names, cancel)
        with patch.object(backup,'_snapshot',drift):
            with self.assertRaisesRegex(ValueError,'变化'):
                self.action('backup')
        self.assertFalse(self.action('backup_list')['rows'])

    def test_unrelated_or_outside_file_rejected_even_with_new_manifest(self):
        import hashlib
        import json
        from zipfile import ZipFile
        for injected in ('我的项目/../outside.json', 'app/a.py', '工作资料/CON.txt', '工作资料/a:b'):
            with self.subTest(path=injected):
                result = self.action('backup')
                archive = Path(result['path'])
                manifest = archive.with_name(backup.MANIFEST)
                data = json.loads(manifest.read_bytes())
                with ZipFile(archive,'a') as z:
                    z.writestr(injected,b'new')
                data['files'][injected] = hashlib.sha256(b'new').hexdigest()
                data['archive'] = hashlib.sha256(archive.read_bytes()).hexdigest()
                manifest.write_text(json.dumps(data),encoding='utf8')
                with self.assertRaises(ValueError):
                    self.action('restore_backup',key=result['key'],confirm=True)
                self.assertEqual(list(self.parent.iterdir()), [self.home])