import unittest
from unittest.mock import patch

from src.engine.stt_engine import ModelManager
from src.ui.download_dialog import run_download_dialog


class DownloadDialogTests(unittest.TestCase):
    def test_exit_code_follows_the_download(self):
        with patch.object(ModelManager, "download", return_value="folder"):
            self.assertEqual(run_download_dialog(), 0)
        with patch.object(ModelManager, "download", side_effect=RuntimeError("offline")), \
                patch("src.ui.download_dialog.QMessageBox.warning") as warning:
            self.assertEqual(run_download_dialog(), 1)
        warning.assert_called_once()
