from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import shutil
import sync


class ImportTests(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        shutil.copytree(sync.ROOT / 'kit', root / 'kit')
        self.enterContext(patch.object(sync, 'ROOT', root))
        self.enterContext(redirect_stdout(StringIO()))
        self.clients = [root / name for name in ('desktop', 'android')]
        for path in self.clients:
            path.mkdir()
        sync.sync(self.clients, write=True)
        self.a, self.b = [client / 'vendor/proteus-ui' for client in self.clients]

    def test_idempotent_and_detects_drift(self):
        a = self.a / 'motion.rs'
        a.touch()
        before = a.stat().st_ino
        sync.sync(self.clients, write=True)
        self.assertEqual(a.stat().st_ino, before)
        source = sync.ROOT / 'kit/motion.rs'
        source.write_text('// changed')
        with self.assertRaisesRegex(SystemExit, 'Outdated'):
            sync.sync(self.clients, write=False)
        sync.sync(self.clients, write=True)
        self.assertEqual(a.read_bytes(), source.read_bytes())
        self.assertEqual(sync.inventory(self.a), sync.inventory(self.b))

    def test_never_overwrites_modified_snapshot(self):
        before = sync.inventory(self.a)
        (sync.ROOT / 'kit/motion.rs').write_text('// newer')
        (self.b / 'motion.rs').write_text('// local')
        with self.assertRaisesRegex(SystemExit, 'Local changes'):
            sync.sync(self.clients, write=True)
        self.assertEqual(before, sync.inventory(self.a))
        self.assertEqual((self.b / 'motion.rs').read_text(), '// local')

    def test_missing_art_fails_before_import(self):
        (sync.ROOT / 'kit/icons/check.svg').unlink()
        with self.assertRaisesRegex(SystemExit, 'icons.rs'):
            sync.sync(self.clients, write=True)
