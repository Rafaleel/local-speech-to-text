import os
import threading
import wave
import numpy as np
import sounddevice as sd

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
BEEP_UP_PATH = os.path.join(BASE_DIR, "beep_up.wav")
BEEP_DOWN_PATH = os.path.join(BASE_DIR, "beep_down.wav")


def _resample(audio: np.ndarray, orig_sr: int, target_sr: int) -> np.ndarray:
    """Resample audio array using linear interpolation."""

    if orig_sr == target_sr:
        return audio
    num_samples = int(len(audio) * target_sr / orig_sr)
    indices = np.linspace(0, len(audio) - 1, num_samples)
    if audio.ndim == 1:
        return np.interp(indices, np.arange(len(audio)), audio)
    else:
        resampled = np.zeros((num_samples, audio.shape[1]), dtype=audio.dtype)
        x_orig = np.arange(len(audio))
        for ch in range(audio.shape[1]):
            resampled[:, ch] = np.interp(indices, x_orig, audio[:, ch])
        return resampled


class CuePlayer:
    """One output stream shared by the cues, kept open while they are in use.

    A newly opened stream loses its first moments (Bluetooth headphones most of
    all), and sd.play() stops whatever is still sounding.
    """

    RATE = 48000  # Linux audio servers dislike 44100 Hz
    LEAD_IN = 0.25  # silence that absorbs the wake-up of a cold device
    IDLE = 30.0  # then close: an open stream keeps the computer from sleeping

    def __init__(self):
        self._lock = threading.Lock()
        self._stream = None
        self._buffer_lock = threading.Lock()  # never held while closing: close() waits for _fill
        self._pending = np.zeros((0, 2), dtype=np.float32)
        self._timer = None

    def play(self, samples: np.ndarray):
        """Queue stereo float32 samples at RATE, mixed over anything still playing."""
        with self._lock:
            cold = self._stream is None or not self._stream.active
            if cold:
                self._discard()
                lead = np.zeros((int(self.RATE * self.LEAD_IN), 2), dtype=np.float32)
                samples = np.concatenate([lead, samples])
                self._pending = lead[:0]
            with self._buffer_lock:
                mixed = np.zeros((max(len(samples), len(self._pending)), 2), dtype=np.float32)
                mixed[:len(self._pending)] += self._pending
                mixed[:len(samples)] += samples
                self._pending = mixed
            if cold:  # started only now, so the first callback already has the cue
                stream = sd.OutputStream(
                    samplerate=self.RATE, channels=2, dtype="float32",
                    latency="low", callback=self._fill)
                stream.start()
                self._stream = stream
            if self._timer:
                self._timer.cancel()
            self._timer = threading.Timer(self.IDLE, self.close)
            self._timer.daemon = True
            self._timer.start()

    def _fill(self, outdata, frames, time_info, status):
        with self._buffer_lock:
            chunk = self._pending[:frames]
            self._pending = self._pending[frames:]
        outdata[:len(chunk)] = chunk
        outdata[len(chunk):] = 0

    def _discard(self):
        if self._stream is not None:
            self._stream.close()
            self._stream = None

    def close(self):
        with self._lock:
            self._discard()


_player = CuePlayer()


def _play_wav(file_path: str, volume: float = 0.40):
    """Play a 16-bit stereo WAV without blocking the interface."""
    def run():
        try:
            with wave.open(file_path, "rb") as wf:
                framerate = wf.getframerate()
                frames = wf.readframes(wf.getnframes())
            audio = np.frombuffer(frames, dtype=np.int16).reshape(-1, 2)
            audio = audio.astype(np.float32) / 32768.0 * volume
            _player.play(_resample(audio, framerate, CuePlayer.RATE).astype(np.float32))
        except Exception as e:
            print(f"[AudioCues] Error playing WAV {file_path}: {e}", flush=True)

    threading.Thread(target=run, daemon=True).start()


def play_start_sound():
    """Play beep_up.wav at 40% volume (start recording)."""
    _play_wav(BEEP_UP_PATH, volume=0.40)


def play_stop_sound():
    """Play beep_down.wav at 40% volume (stop recording)."""
    _play_wav(BEEP_DOWN_PATH, volume=0.40)


def play_cancel_sound():
    """Play beep_down.wav at 40% volume (cancel recording)."""
    _play_wav(BEEP_DOWN_PATH, volume=0.40)
