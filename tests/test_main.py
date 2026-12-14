"""Hotkey state stays in step with the recorder."""
import unittest
from unittest.mock import MagicMock

from main import VoiceToTextApp


def fake_app(recording=False):
    app = MagicMock()
    app.review_dialog = None
    app.transcribe_worker = None
    app.recorder.is_recording = recording
    app.db.get_setting.return_value = "false"
    return app


class HotkeySyncTests(unittest.TestCase):
    def test_refused_start_resets_listener(self):
        app = fake_app()
        app.transcribe_worker = object()
        VoiceToTextApp.start_recording(app)
        app.hotkey_listener.sync_recording.assert_called_with(False)

    def test_microphone_error_resets_listener(self):
        app = fake_app()
        app.recorder.start_recording.side_effect = OSError("no mic")
        VoiceToTextApp.start_recording(app)
        app.hotkey_listener.sync_recording.assert_called_with(False)

    def test_start_marks_listener_recording(self):
        app = fake_app()
        app.recorder.start_recording.side_effect = lambda *_: setattr(app.recorder, "is_recording", True)
        VoiceToTextApp.start_recording(app)
        app.hotkey_listener.sync_recording.assert_called_with(True)

    def test_cancel_from_pill_resets_listener(self):
        app = fake_app(recording=True)
        VoiceToTextApp.cancel_recording(app)
        app.hotkey_listener.sync_recording.assert_called_with(False)

    def test_pending_cancel_message(self):
        app = fake_app(recording=True)
        VoiceToTextApp.show_cancel_pending(app, True)
        app.floating_pill.set_status.assert_called_with("recording", "Pressione Esc de novo para cancelar")
        VoiceToTextApp.show_cancel_pending(app, False)
        app.floating_pill.set_status.assert_called_with("recording", "Gravando...")


class QuitTests(unittest.TestCase):
    def test_quit_keeps_a_transcription_that_is_only_sharing_the_time_with_a_download(self):
        for ready, percent, waits in ((True, 40, True), (False, 40, False), (False, None, True)):
            app = fake_app()
            app.transcribe_worker = MagicMock(model_ready=ready)
            app.floating_pill.download_percent = percent
            VoiceToTextApp.quit_app(app)
            self.assertEqual(app.app.quit.called, not waits, (ready, percent))
