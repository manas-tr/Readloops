from pathlib import Path
import tempfile
import unittest
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from prepare_container_models import prepare,FILES


class ContainerModelTests(unittest.TestCase):
    def test_cache_is_complete_idempotent_and_repairs_corruption(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);source=root/'source';target=root/'cache'
            original=source/'faster-whisper-medium';original.mkdir(parents=True)
            for name in FILES:(original/name).write_bytes(b'synthetic-model-test')
            prepare(source,target)
            cached=target/original.name/'model.bin'
            stamp=cached.stat().st_mtime_ns
            prepare(source,target)
            self.assertEqual(stamp,cached.stat().st_mtime_ns)
            cached.write_bytes(b'corrupted-model-test')
            prepare(source,target)
            self.assertEqual(cached.read_bytes(),b'synthetic-model-test')

    def test_missing_medium_fails_before_starting_app(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):prepare(Path(folder),Path(folder)/'cache')
