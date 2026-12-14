# PyInstaller runtime hook. faster-whisper imports PyAV to decode audio files, which this app
# never does (it passes arrays). PyAV's wheels carry GPL codecs, so an empty module stands in.
import sys
import types

sys.modules["av"] = types.ModuleType("av")
