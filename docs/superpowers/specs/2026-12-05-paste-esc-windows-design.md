# Auto-paste under the pointer, double-Esc cancel, and Windows support

## Intent

Dictated text should land where the mouse pointer is, without a manual Ctrl+V. A single
accidental Esc must not throw away a recording. The app should install and run on Windows.

## Goals

1. When a transcription is ready, click at the current pointer position and paste.
2. Cancelling with Esc takes two presses.
3. A Windows installer, built from this repository.

Non-goals: restoring the previous clipboard, auto-paste on KDE or other Wayland desktops
(they keep copy-only), code signing, auto-update, macOS.

Anti-goals: pasting when the user did not expect it (review dialog, pointer on the pill);
losing a transcription because pasting failed.

## Approaches

| Approach | Trade-off | Decision |
|---|---|---|
| Extend the repository's GNOME Shell extension to click, paste and grab Esc | Needs install and re-login; may need updates per GNOME release | **Chosen** |
| XDG RemoteDesktop portal | No extension, but a permission prompt, more code, and no Esc fix | Rejected |
| `ydotool` | Extra package and a privileged input daemon; no Esc fix | Rejected |

Windows and X11 use `pynput`'s mouse and keyboard controllers (already a dependency).

## Behaviour

### Double Esc

- First Esc while recording: recording continues, the pill shows
  "Pressione Esc de novo para cancelar".
- Second Esc within 3 seconds: cancel, as today. After 3 seconds the pill returns to
  "Gravando..." and the next Esc counts as a first one.
- A held key (auto-repeat) counts as one press.
- Start and stop clear the pending state.
- The UDP `CANCEL` command follows the same two-step rule.
- The pill's X button still cancels with one click, and must also reset the hotkey
  listener's recording flag (today it does not, so the next Ctrl+Space is swallowed).

### Auto-paste

- New setting "Colar automaticamente onde está o mouse", on by default.
- The pointer position used is the one at the moment the text is ready.
- The app copies the text, waits briefly for the clipboard to sync, then asks the
  platform to left-click and send Ctrl+V. Auto-paste copies even if "copy" is off.
- Copy only (no click) when: the pointer is over the pill or is not over an application
  window, review-before-copy is on, or no paste backend is available. If the backend is
  missing, the pill says the text was copied and the extension is not active.
- Terminals get Ctrl+Shift+V (recognised by window class on GNOME and Windows;
  unrecognised terminals will not paste).
- A paste failure never affects history or the clipboard copy.

## How

- **Paste backend** (`src/utils/injector.py`): one entry point that picks GNOME
  extension (Wayland GNOME, over D-Bus with `PySide6.QtDBus`) or `pynput` (Windows, X11).
- **Extension** (`packaging/gnome-backdrop`, keeping its UUID so installs upgrade):
  D-Bus object exposing `Paste() -> bool`, `SetRecording(bool)` and an `EscapePressed`
  signal. `Paste` takes no text, only pastes the clipboard, and returns false when it
  did not click. Esc is grabbed only while recording (so the focused app does not
  receive it) and released on stop, cancel, disable, and when the app leaves the bus.
- **Esc logic** lives in `GlobalHotkeyListener`, so every Esc source shares it.

## Windows

- Data in `%LOCALAPPDATA%\voice-to-text`.
- NVIDIA DLLs loaded from `nvidia/*/bin` with `os.add_dll_directory`; CPU fallback as today.
- `packaging/voice-to-text.spec` handles Windows libraries, `pynput` Windows backends
  and an `.ico` icon.
- Inno Setup installer: per-user install, Start menu entry, optional desktop shortcut and
  start with Windows, uninstaller that keeps the user's history.
- The installer bundles the NVIDIA libraries so the GPU works out of the box
  (proposal; expect a download around 1 GB. Without them it is much smaller and CPU only).
  The speech model is still downloaded on first use.
- A GitHub Actions workflow on `windows-latest` builds the installer as an artifact.
- Windows hides stdout in windowed builds: verify model download works there.

Known limits: on Windows, Esc also reaches the focused app, and pasting into programs
running as administrator is blocked by the system.

## Verification

- Automated: Esc two-step timing, paste/copy-only decision, data directory per platform.
- Manual on GNOME/Wayland: paste into a native Wayland app, an XWayland app and a
  terminal; Esc with a native Wayland app focused.
- Windows: the workflow proves the build. Behaviour on a real Windows machine stays
  unverified until someone runs the installer.

## Delivery order

Double Esc, then auto-paste, then Windows. Local commits only; push, PR and merge need
the owner's approval (the Windows build cannot run before a push).

## Left to the builder

Delays, D-Bus names, terminal class list, workflow and installer details.
