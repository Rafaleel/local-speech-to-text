"""Two-step Esc cancel."""
import unittest
from unittest.mock import MagicMock, patch

from src.utils import hotkey
from src.utils.hotkey import GlobalHotkeyListener


class DoubleEscTests(unittest.TestCase):
    def setUp(self):
        self.pending, self.cancels = [], []
        self.now = 100.0
        clock = patch.object(hotkey.time, "monotonic", lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.listener = GlobalHotkeyListener(
            on_cancel_recording=lambda: self.cancels.append(1),
            on_cancel_pending=self.pending.append,
        )
        self.listener.sync_recording(True)
        self.addCleanup(self.listener.sync_recording, False)

    def test_first_esc_only_arms(self):
        self.listener.request_cancel()
        self.assertEqual(self.pending, [True])
        self.assertEqual(self.cancels, [])
        self.assertTrue(self.listener.is_recording)

    def test_second_esc_cancels(self):
        self.listener.request_cancel()
        self.now += 1.0
        self.listener.request_cancel()
        self.assertEqual(self.cancels, [1])
        self.assertFalse(self.listener.is_recording)

    def test_expired_press_arms_again(self):
        self.listener.request_cancel()
        self.now += 3.5
        self.listener.request_cancel()
        self.assertEqual(self.cancels, [])
        self.assertEqual(self.pending, [True, True])

    def test_expiry_emits_pending_false(self):
        self.listener.request_cancel()
        self.listener._expire_cancel()
        self.assertEqual(self.pending, [True, False])

    def test_idle_esc_ignored(self):
        self.listener.sync_recording(False)
        self.listener.request_cancel()
        self.assertEqual((self.pending, self.cancels), ([], []))

    def test_sync_recording_clears_pending(self):
        self.listener.request_cancel()
        self.listener.sync_recording(True)
        self.listener.request_cancel()
        self.assertEqual(self.cancels, [])

    @unittest.skipUnless(hotkey.PYNPUT_AVAILABLE, "pynput unavailable")
    def test_held_key_counts_once(self):
        esc = hotkey.keyboard.Key.esc
        self.listener._on_press(esc)
        self.listener._on_press(esc)
        self.assertEqual(self.cancels, [])
        self.listener._on_release(esc)
        self.now += 0.5
        self.listener._on_press(esc)
        self.assertEqual(self.cancels, [1])

    @unittest.skipUnless(hotkey.PYNPUT_AVAILABLE, "pynput unavailable")
    def test_hold_mode_keeps_pill_recording_on_unrelated_release(self):
        self.listener.set_mode("hold")
        self.listener._on_release(hotkey.keyboard.Key.esc)
        self.assertIsNone(self.listener._hold_stop_timer)

    @unittest.skipUnless(hotkey.PYNPUT_AVAILABLE, "pynput unavailable")
    def test_hold_combination_adopts_pill_recording(self):
        self.listener.set_mode("hold")
        self.listener._on_press(hotkey.keyboard.Key.ctrl_l)
        self.listener._on_press(hotkey.keyboard.Key.space)
        self.listener._on_release(hotkey.keyboard.Key.space)
        self.assertIsNotNone(self.listener._hold_stop_timer)

    def test_sync_recording_tells_the_extension(self):
        self.listener.extension = MagicMock()
        self.listener.sync_recording(True)
        self.listener.extension.set_recording.assert_called_with(True)
        self.listener.sync_recording(False)
        self.listener.extension.set_recording.assert_called_with(False)

    def test_one_press_seen_by_two_sources_does_not_cancel(self):
        self.listener.request_cancel()
        self.now += 0.01
        self.listener.request_cancel()
        self.assertEqual(self.cancels, [])
        self.now += 0.5
        self.listener.request_cancel()
        self.assertEqual(self.cancels, [1])
