import unittest
from unittest.mock import patch

import numpy as np

from src.audio.audio_cues import CuePlayer


class CuePlayerTests(unittest.TestCase):
    def test_one_stream_with_lead_in_and_overlapping_cues(self):
        with patch("src.audio.audio_cues.sd.OutputStream") as stream:
            player = CuePlayer()
            player.LEAD_IN = 2 / player.RATE
            player.play(np.full((3, 2), 0.25, dtype=np.float32))
            player.play(np.full((1, 2), 0.5, dtype=np.float32))
            out = np.ones((6, 2), dtype=np.float32)
            player._fill(out, 6, None, None)
            player.close()
        self.assertEqual(stream.call_count, 1)
        # the second cue starts over the lead-in; the first one is not cut off
        self.assertEqual(out[:, 0].tolist(), [0.5, 0.0, 0.25, 0.25, 0.25, 0.0])
