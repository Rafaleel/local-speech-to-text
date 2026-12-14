import ctypes
import gc
import glob
import os
import threading
import time
from typing import Optional
import numpy as np
from PySide6.QtCore import QThread, Signal


def nvidia_library_files(search_dirs: list, platform: str) -> list:
    """Libraries shipped by the pip NVIDIA wheels (DLLs in bin on Windows)."""
    folder, pattern = ("bin", "*.dll") if platform == "win32" else ("lib", "*.so*")
    return [
        lib for sp in search_dirs
        for lib in sorted(glob.glob(os.path.join(sp, "nvidia", "*", folder, pattern)))
    ]


def _load_nvidia_libraries():
    """Dynamically load NVIDIA libraries (cublas, cudnn) installed via pip."""
    try:
        import site
        import sys
        search_dirs = list(site.getsitepackages())
        if getattr(sys, "frozen", False):
            search_dirs.insert(0, sys._MEIPASS)
        libraries = nvidia_library_files(search_dirs, sys.platform)
        if sys.platform == "win32":
            # CTranslate2 loads these by name later, so their folders must be searchable.
            for folder in {os.path.dirname(lib) for lib in libraries}:
                os.add_dll_directory(folder)
                os.environ["PATH"] = folder + os.pathsep + os.environ["PATH"]
        for lib_file in libraries:
            try:
                ctypes.CDLL(lib_file)
            except Exception:
                pass
    except Exception:
        pass


_load_nvidia_libraries()


def _progress_bar_class(on_progress):
    from tqdm.auto import tqdm

    reported = [0]  # huggingface_hub drives two byte bars: never let the number go back

    class ProgressBar(tqdm):
        """Silent bar that reports the percentage of the byte counters."""

        def __init__(self, *args, **kwargs):
            kwargs.pop("name", None)
            self.counts_bytes = kwargs.get("unit") == "B"
            kwargs["disable"] = True
            super().__init__(*args, **kwargs)

        def update(self, n=1):
            self.n += n or 0
            # Small files finish before model.bin is added to the total.
            if self.counts_bytes and (self.total or 0) > 50_000_000:
                percent = min(99, int(self.n * 100 / self.total))
                if percent > reported[0]:
                    reported[0] = percent
                    on_progress(percent)

    return ProgressBar


def _normalize_model(name: str) -> str:
    # Older databases hold this; taken as a repository id, it has no model.bin.
    return "large-v3" if name == "openai/whisper-large-v3" else name


class ModelManager:
    _loaded_model = None
    _current_key = None
    _active_device = "cpu"
    _lock = threading.Lock()
    _download_lock = threading.Lock()

    @classmethod
    def download(cls, model_size: str, on_progress=None) -> str:
        """Return the local model folder, downloading it first if needed.

        on_progress gets 0 when a download starts, then up to 100 when done.
        """
        model_size = _normalize_model(model_size)
        if os.path.isdir(model_size):
            return model_size
        from faster_whisper import utils

        with cls._download_lock:
            try:
                path = utils.download_model(model_size, local_files_only=True)
                if os.path.isfile(os.path.join(path, "model.bin")):
                    return path
            except Exception:
                pass  # not cached yet

            print(f"[STTEngine] Downloading model '{model_size}'...", flush=True)
            if on_progress:
                on_progress(0)
                # faster-whisper offers no progress hook, only this silent bar.
                utils.disabled_tqdm = _progress_bar_class(on_progress)
            try:
                path = utils.download_model(model_size)
            except Exception as error:
                raise RuntimeError(
                    f"Não foi possível baixar o modelo '{model_size}'. "
                    f"Verifique a internet e tente de novo. ({error})"
                ) from error
            if on_progress:
                on_progress(100)
            print(f"[STTEngine] Model '{model_size}' downloaded.", flush=True)
            return path

    @classmethod
    def get_model(
        cls,
        model_size: str = "large-v3-turbo",
        device: str = "cuda",
        compute_type: str = "float16",
        on_progress=None
    ):
        model_size = _normalize_model(model_size)
        with cls._lock:
            key = (model_size, device, compute_type)
            if cls._loaded_model is not None and cls._current_key == key:
                return cls._loaded_model, cls._active_device

        from faster_whisper import WhisperModel

        # Outside the GPU fallback below: a network error is not a CUDA error.
        model_path = cls.download(model_size, on_progress)

        if device == "cuda":
            try:
                print(
                    f"[STTEngine] Loading model '{model_size}' on GPU "
                    f"(NVIDIA CUDA, compute_type={compute_type})...",
                    flush=True
                )
                model = WhisperModel(
                    model_path, device="cuda", compute_type=compute_type
                )
                cls._loaded_model = model
                cls._current_key = key
                cls._active_device = "cuda"
                print(
                    f"[STTEngine] Model '{model_size}' loaded into GPU VRAM "
                    "successfully.",
                    flush=True
                )
                return model, "cuda"
            except Exception as e:
                print(
                    f"[STTEngine] GPU CUDA initialization failed ({e}). "
                    "Falling back to CPU (int8)...",
                    flush=True
                )

        print(
            f"[STTEngine] Loading model '{model_size}' on CPU (int8)...",
            flush=True
        )
        model = WhisperModel(model_path, device="cpu", compute_type="int8")
        cls._loaded_model = model
        cls._current_key = key
        cls._active_device = "cpu"
        print(
            f"[STTEngine] Model '{model_size}' loaded successfully on CPU.",
            flush=True
        )
        return model, "cpu"

    @classmethod
    def unload_model(cls, reason: str = ""):
        with cls._lock:
            if cls._loaded_model is not None:
                del cls._loaded_model
                cls._loaded_model = None
                cls._current_key = None
                cls._active_device = "cpu"
                gc.collect()
                try:
                    import torch
                    if torch.cuda.is_available():
                        torch.cuda.empty_cache()
                except Exception:
                    pass
                print(
                    f"[STTEngine] VRAM/Memory released. {reason}", flush=True)


class TranscribeWorker(QThread):
    finished_signal = Signal(str, str, float)  # text, language, duration
    failed_signal = Signal(str)
    status_signal = Signal(str)
    download_signal = Signal(int)

    def __init__(
        self,
        audio_data: np.ndarray,
        sample_rate: int = 16000,
        model_size: str = "large-v3-turbo",
        device: str = "cuda",
        compute_type: str = "float16",
        vram_offload_policy: str = "never",
        language: str = "auto",
        initial_prompt: Optional[str] = None,
        hotwords: Optional[str] = None
    ):
        super().__init__()
        self.audio_data = audio_data
        self.sample_rate = sample_rate
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self.vram_offload_policy = vram_offload_policy
        self.language = language
        self.initial_prompt = initial_prompt
        self.hotwords = hotwords
        self.model_ready = False  # until then the worker may be waiting on a download

    def run(self):
        start_time = time.time()
        try:
            if len(self.audio_data) == 0:
                self.finished_signal.emit("", "pt", 0.0)
                return

            duration = len(self.audio_data) / self.sample_rate

            self.status_signal.emit("Preparando modelo…")
            model, active_device = ModelManager.get_model(
                model_size=self.model_size,
                device=self.device,
                compute_type=self.compute_type,
                on_progress=self.download_signal.emit
            )
            self.model_ready = True

            status_msg = (
                "Transcrevendo (GPU CUDA)..."
                if active_device == "cuda" else "Transcrevendo (CPU)..."
            )
            self.status_signal.emit(status_msg)

            transcribe_lang = None if self.language == "auto" else self.language

            segments, info = model.transcribe(
                self.audio_data,
                beam_size=5,
                task="transcribe",
                language=transcribe_lang,
                condition_on_previous_text=False,
                initial_prompt=self.initial_prompt,
                hotwords=self.hotwords,
                vad_filter=True,
                vad_parameters=dict(min_silence_duration_ms=400),
                no_speech_threshold=0.6
            )
            full_text = " ".join(segment.text.strip() for segment in segments).strip()
            elapsed = time.time() - start_time
            print(
                f"[STTEngine] {active_device.upper()} | {self.model_size} | "
                f"{info.language} | {elapsed:.2f}s",
                flush=True
            )

            self.finished_signal.emit(full_text, info.language, duration)

        except Exception as e:
            print(f"[STTEngine] Transcription error: {e}", flush=True)
            self.failed_signal.emit(str(e))
