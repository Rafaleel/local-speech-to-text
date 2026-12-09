"""Pasting under the pointer, and when not to."""
import os
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QPoint, QRect

import main
from main import VoiceToTextApp
from src.utils import injector
from src.utils.injector import TextInjector, is_terminal


def pill(rect):
    widget = MagicMock()
    widget.isVisible.return_value = True
    widget.frameGeometry.return_value = rect
    return widget


class BackendTests(unittest.TestCase):
    def setUp(self):
        cursor = patch.object(injector.QCursor, "pos", return_value=QPoint(10, 10))
        cursor.start()
        self.addCleanup(cursor.stop)

    def paste(self, widget, wayland=False, window_class="", **backend):
        with patch.object(injector, "_is_wayland", return_value=wayland), \
                patch.object(injector, "_window_class_under_pointer", return_value=window_class), \
                patch.object(injector, "_send_click_and_paste", **backend) as send:
            return TextInjector.paste_at_pointer(widget), send

    def test_pointer_over_pill_does_not_click(self):
        result, send = self.paste(pill(QRect(0, 0, 100, 50)))
        self.assertEqual(result, "skipped")
        send.assert_not_called()

    def test_pastes_elsewhere(self):
        result, send = self.paste(pill(QRect(500, 500, 100, 50)))
        self.assertEqual(result, "pasted")
        send.assert_called_once_with(False)

    def test_terminal_uses_shift(self):
        _, send = self.paste(pill(QRect(500, 500, 1, 1)), window_class="ConsoleWindowClass")
        send.assert_called_once_with(True)

    def test_desktop_and_taskbar_are_skipped(self):
        result, send = self.paste(pill(QRect(500, 500, 1, 1)), window_class="Shell_TrayWnd")
        self.assertEqual(result, "skipped")
        send.assert_not_called()

    def test_backend_error_is_unavailable(self):
        result, _ = self.paste(pill(QRect(500, 500, 1, 1)), side_effect=RuntimeError("x"))
        self.assertEqual(result, "unavailable")

    def test_gnome_replies(self):
        for reply, expected in ((True, "pasted"), (False, "skipped"), (None, "unavailable")):
            with patch.object(injector, "_call_extension", return_value=reply):
                result, _ = self.paste(pill(QRect()), wayland=True)
            self.assertEqual(result, expected)

    def test_terminal_names(self):
        self.assertTrue(is_terminal("Org.Gnome.Console"))
        self.assertFalse(is_terminal("firefox"))


class DeliveryTests(unittest.TestCase):
    def deliver(self, settings, text="oi", save_error=False, **kwargs):
        app = MagicMock()
        app.db.get_setting.side_effect = lambda key, default="": settings.get(key, default)
        if save_error:
            app.db.add_transcription.side_effect = OSError("disk")
        with patch.object(main.TextInjector, "copy_to_clipboard", return_value=True) as copy, \
                patch.object(main.QTimer, "singleShot") as later:
            VoiceToTextApp._deliver_transcription(app, text, "pt", 1.0, **kwargs)
        return copy, later

    def test_auto_paste_copies_even_with_copy_off(self):
        copy, later = self.deliver({"copy_to_clipboard": "false", "auto_paste": "true"})
        copy.assert_called_once_with("oi")
        later.assert_called_once()

    def test_review_never_pastes(self):
        _, later = self.deliver({}, copy=True)
        later.assert_not_called()

    def test_empty_text_never_pastes(self):
        _, later = self.deliver({}, text="")
        later.assert_not_called()

    def test_history_failure_keeps_text_and_does_not_paste(self):
        copy, later = self.deliver({"copy_to_clipboard": "false"}, save_error=True)
        copy.assert_called_once_with("oi")
        later.assert_not_called()

    def test_disabled_setting_does_not_paste(self):
        _, later = self.deliver({"auto_paste": "false"})
        later.assert_not_called()

    def test_no_click_once_the_pill_moved_on(self):
        app = MagicMock()
        app.floating_pill.status_state = "recording"
        with patch.object(main.TextInjector, "paste_at_pointer") as paste:
            VoiceToTextApp._paste_transcription(app)
        paste.assert_not_called()

    def test_status_after_paste(self):
        for result, message in (("pasted", "Texto colado"), ("skipped", "Texto copiado"),
                                ("unavailable", "Texto copiado (extensão inativa)")):
            app = MagicMock()
            app.floating_pill.status_state = "success"
            with patch.object(main.TextInjector, "paste_at_pointer", return_value=result), \
                    patch.object(main, "is_wayland", return_value=True):
                VoiceToTextApp._paste_transcription(app)
            app.floating_pill.set_status.assert_called_with("success", message)
