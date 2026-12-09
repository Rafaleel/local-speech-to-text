"""Windows paths and libraries, checked on any platform."""
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from main import ensure_streams
from src.db.database import default_data_dir
from src.engine.stt_engine import nvidia_library_files


class DataDirTests(unittest.TestCase):
    def test_windows_uses_local_app_data(self):
        with patch.object(sys, "platform", "win32"), \
                patch.dict(os.environ, {"LOCALAPPDATA": "/appdata"}):
            self.assertEqual(default_data_dir(), os.path.join("/appdata", "voice-to-text"))

    def test_linux_keeps_xdg(self):
        with patch.object(sys, "platform", "linux"), \
                patch.dict(os.environ, {"XDG_DATA_HOME": "/xdg"}):
            self.assertEqual(default_data_dir(), os.path.join("/xdg", "voice-to-text"))


class NvidiaTests(unittest.TestCase):
    def test_finds_libraries_per_platform(self):
        with tempfile.TemporaryDirectory() as root:
            dll = Path(root, "nvidia", "cublas", "bin", "cublas64_12.dll")
            so = Path(root, "nvidia", "cublas", "lib", "libcublas.so.12")
            for path in (dll, so):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
            self.assertEqual(nvidia_library_files([root], "win32"), [str(dll)])
            self.assertEqual(nvidia_library_files([root], "linux"), [str(so)])


class StreamTests(unittest.TestCase):
    def test_windowed_build_gets_writable_streams(self):
        with patch.object(sys, "stdout", None), patch.object(sys, "stderr", io.StringIO()) as err:
            ensure_streams()
            sys.stdout.write("ok")
            sys.stdout.close()
            self.assertIs(sys.stderr, err)
