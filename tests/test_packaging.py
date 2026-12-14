import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "packaging"))


class PackagingTests(unittest.TestCase):
    def test_speech_engine_imports_without_pyav(self):
        hook = ROOT / "packaging" / "runtime_no_av.py"
        code = f"exec(open({str(hook)!r}).read()); from faster_whisper import WhisperModel, utils"
        env = {**os.environ, "PYTHONPATH": str(ROOT)}
        subprocess.run([sys.executable, "-c", code], check=True, env=env, cwd=ROOT)

    @unittest.skipUnless(sys.platform == "win32", "only the Windows installer ships the notices")
    def test_notices_cover_the_shipped_libraries(self):
        try:
            import make_notices
            notices = make_notices.build_notices()
        except ImportError as error:  # no NVIDIA wheels or `packaging` in this environment
            self.skipTest(str(error))
        for name in ("PySide6", "pynput", "ctranslate2", "nvidia-cudnn-cu12", "GNU LESSER GENERAL PUBLIC LICENSE"):
            self.assertIn(name, notices)
        self.assertNotIn("\nav ", notices)
