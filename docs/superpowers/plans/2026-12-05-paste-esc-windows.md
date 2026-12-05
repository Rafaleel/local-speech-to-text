# Auto-paste, Double-Esc and Windows Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Paste dictated text under the mouse pointer, require two Esc presses to cancel, and ship a Windows installer.

**Architecture:** Esc confirmation lives in `GlobalHotkeyListener`. `TextInjector` gains one paste entry point backed by the GNOME extension (D-Bus) or `pynput`. Windows needs path/library fixes, an Inno Setup script and a GitHub Actions build.

**Tech Stack:** Python, PySide6 (incl. QtDBus), pynput, GNOME Shell 51 extension (GJS), PyInstaller, Inno Setup. No new Python dependencies in `requirements.txt`.

**Spec:** `docs/superpowers/specs/2026-12-05-paste-esc-windows-design.md`

## Global Constraints

- Code, comments, docs and commits in English; UI strings in Portuguese.
- Copy, exact: "Pressione Esc de novo para cancelar", "Gravando...", "Colar automaticamente onde está o mouse".
- Confirmation window: 3 seconds. A held Esc counts as one press.
- Setting key `auto_paste`, default `'true'`.
- A paste failure never affects history or the clipboard copy.
- Keep the extension UUID `voice-to-text-backdrop@local`.
- Local commits only on `feat/paste-esc-windows`; no push.
- Tests: `QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests` (baseline: 16 pass).

## Review Focus

- Recording started or cancelled from the pill, then Esc / Ctrl+Space: both must still work (Task 1).
- Start refused (transcription running, review open, no microphone): next Ctrl+Space must start, not "stop" (Task 1).
- Pointer on the pill when text is ready (user stopped by clicking it): copy only (Task 2).
- Extension missing, old or disabled: text is copied, pill says so, no exception (Task 2).
- App quits or crashes while recording: Esc must be released by the extension (Task 3, manual).

---

### Task 1: Double-Esc cancel

**Files:** Modify `src/utils/hotkey.py`, `main.py`, `src/ui/floating_widget.py` (only if the recording state does not show its message), `README.md`. Create `tests/test_hotkey.py`.

**Interfaces (Produces):** on `GlobalHotkeyListener`:
- `cancel_pending_signal = Signal(bool)`; constructor arg `on_cancel_pending`.
- `request_cancel() -> None`: used by pynput Esc, UDP `CANCEL` and Task 3.
- `sync_recording(recording: bool) -> None`: sets `is_recording`, clears pending state and timers.
- `CANCEL_CONFIRM_SECONDS = 3.0`.

- [ ] **Step 1: Failing tests** (`time.monotonic` patched; signals collected in lists):
  - `test_first_esc_only_arms`: one `request_cancel()` while recording → pending `[True]`, no cancel, `is_recording` still True.
  - `test_second_esc_cancels`: second call at +1.0s → one cancel, `is_recording` False.
  - `test_expired_press_arms_again`: second call at +3.5s → no cancel.
  - `test_expiry_emits_pending_false` (call the expiry callback directly).
  - `test_held_key_counts_once`: `_on_press(esc)` twice with no release → no cancel; release then press → cancel. Skip if pynput unavailable.
  - `test_idle_esc_ignored`; `test_sync_recording_clears_pending`.
- [ ] **Step 2:** Run tests; new ones fail.
- [ ] **Step 3:** Implement in `hotkey.py`; expiry uses `threading.Timer`, like the hold timer.
- [ ] **Step 4:** `main.py`: pending True → `set_status("recording", "Pressione Esc de novo para cancelar")`, False → `set_status("recording", "Gravando...")` only if still recording. Call `sync_recording(self.recorder.is_recording)` on every exit path of `start_recording`, and after stop and cancel. Check the message is actually visible in the pill in every skin (offscreen render).
- [ ] **Step 5:** All tests pass; update README Esc lines; commit `feat: require a second Esc to cancel a recording`.

### Task 2: Paste entry point, setting and delivery

**Files:** Modify `src/utils/injector.py`, `main.py`, `src/db/database.py`, `src/ui/history_window.py`, `README.md`. Create `tests/test_paste.py`.

**Interfaces (Produces):** in `injector.py`:
- `TextInjector.paste_at_pointer(pill: QWidget) -> str` returning `"pasted"`, `"skipped"` or `"unavailable"`; never raises.
- `is_terminal(window_class: str) -> bool` (case-insensitive list).
- Backend choice: Linux Wayland → D-Bus call `Paste() -> bool` on service `org.gnome.Shell`, path `/org/gnome/Shell/Extensions/VoiceToText`, interface `org.gnome.Shell.Extensions.VoiceToText`, short timeout; error reply → `"unavailable"`. Windows/X11 → `pynput` left click, ~50 ms, Ctrl+V (Ctrl+Shift+V for terminals); skip if the pointer is inside `pill.frameGeometry()`, and on Windows if the window under it is the desktop or taskbar (`Progman`, `WorkerW`, `Shell_TrayWnd`) via `ctypes`.

- [ ] **Step 1: Failing tests** (backends patched): pointer over pill → `"skipped"` with no click; backend raising → `"unavailable"`; D-Bus false → `"skipped"`; terminal class → Shift included; `_deliver_transcription` with `auto_paste` true and `copy_to_clipboard` false still copies then pastes; with review (`copy=True`) never pastes; empty text never pastes; history save failure never pastes.
- [ ] **Step 2:** Run; fail.
- [ ] **Step 3:** Implement. In `main.py`, paste via `QTimer.singleShot(150, …)` after copying (clipboard sync). Status: `"pasted"` → "Texto colado"; `"skipped"` → "Texto copiado"; `"unavailable"` → "Texto copiado (extensão inativa)" on Wayland, "Texto copiado" elsewhere. Add `auto_paste` default and the settings checkbox next to the copy one.
- [ ] **Step 4:** All tests pass; README; commit `feat: paste the transcription under the mouse pointer`.

### Task 3: GNOME extension (paste and Esc)

**Files:** Modify `packaging/gnome-backdrop/extension.js`, `metadata.json` (version 2), `src/utils/injector.py`, `src/utils/hotkey.py`, `README.md`.

**Interfaces:** Consumes `request_cancel()`, `sync_recording()`. Produces D-Bus members `Paste() -> b`, `SetRecording(b)`, signal `EscapePressed()` on the object from Task 2.

- [ ] **Step 1:** `Paste`: pick the actor under `global.get_pointer()` with `global.stage.get_actor_at_pos(Clutter.PickMode.REACTIVE, x, y)`, walk parents to a window actor; return false if none or its role is `voice-to-text-pill`. Otherwise click with a Clutter virtual pointer, wait ~50 ms, send Ctrl+V (Ctrl+Shift+V if `wm_class` is a terminal) with a virtual keyboard, return true.
- [ ] **Step 2:** `SetRecording(true)`: `global.display.grab_accelerator('Escape', Meta.KeyBindingFlags.IGNORE_AUTOREPEAT)`, allow it with `Main.wm.allowKeybinding`, emit `EscapePressed` on activation. Ungrab on `SetRecording(false)`, `disable()`, and when the caller's bus name vanishes.
- [ ] **Step 3:** App side (Wayland only): `sync_recording` sends `SetRecording` asynchronously; `EscapePressed` is connected to `request_cancel` with `QDBusConnection.connect`. A missing extension is silent.
- [ ] **Step 4:** Add a test that `sync_recording` calls the notifier with the right bool; run `gjs`/`node --check`-level syntax check; all tests pass.
- [ ] **Step 5:** README (install, update, re-login); commit `feat: paste and grab Esc through the GNOME extension`.
- [ ] **Step 6 (manual, owner):** reinstall, re-login; paste into a native Wayland app, an XWayland app and a terminal; double Esc with a native app focused; kill the app mid-recording and confirm Esc works elsewhere.

### Task 4: Windows adaptation

**Files:** Modify `src/db/database.py`, `src/engine/stt_engine.py`, `main.py`, `packaging/voice-to-text.spec`. Create `tests/test_windows.py`.

**Interfaces (Produces):** `default_data_dir() -> str` in `database.py` (win32: `%LOCALAPPDATA%\voice-to-text`; else today's XDG path). `nvidia_library_files(search_dirs: list[str], platform: str) -> list[str]` in `stt_engine.py` (win32: `nvidia/*/bin/*.dll`; else `nvidia/*/lib/*.so*`).

- [ ] **Step 1:** Failing tests for both functions with a temporary directory tree and patched `sys.platform` / environment.
- [ ] **Step 2:** Implement; on win32 also `os.add_dll_directory` each DLL folder and prepend it to `PATH`.
- [ ] **Step 3:** `main.py`: replace `None` `sys.stdout`/`sys.stderr` with `os.devnull` writers (windowed build; download progress bars crash otherwise).
- [ ] **Step 4:** Spec file: collect nvidia DLLs on win32, hidden imports `pynput.keyboard._win32`, `pynput.mouse._win32`, `icon=` from the environment variable `VTT_ICON` when set.
- [ ] **Step 5:** All tests pass; commit `feat: support Windows paths, CUDA libraries and packaging`.

### Task 5: Windows installer and CI

**Files:** Create `packaging/windows/make_ico.py` (renders `assets/icon.svg` to `.ico` with Qt), `packaging/windows/installer.iss`, `.github/workflows/windows.yml`. Modify `README.md`.

- [ ] **Step 1:** Installer: `PrivilegesRequired=lowest`, install to `{localappdata}\Programs\Voice to Text`, Start menu entry, optional unchecked tasks for desktop shortcut and start with Windows, fixed `AppId`, no deletion of `%LOCALAPPDATA%\voice-to-text` on uninstall.
- [ ] **Step 2:** Workflow (`workflow_dispatch`, pull requests, `v*` tags) on `windows-latest`: install requirements, `pyinstaller`, `nvidia-cublas-cu12`, `nvidia-cudnn-cu12`; run tests offscreen; make icon; PyInstaller; `iscc`; upload the installer artifact.
- [ ] **Step 3:** Verify locally: `make_ico.py` writes a readable `.ico`; workflow YAML parses; README Windows section stating it is not yet verified on real hardware. Commit `build: add the Windows installer and CI build`.
