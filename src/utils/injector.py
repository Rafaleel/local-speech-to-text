import os
import sys
import time

from PySide6.QtCore import QObject, SLOT, Slot
from PySide6.QtWidgets import QApplication, QWidget
from PySide6.QtGui import QClipboard, QCursor

DBUS_SERVICE = "org.gnome.Shell"
DBUS_PATH = "/org/gnome/Shell/Extensions/VoiceToText"
DBUS_INTERFACE = "org.gnome.Shell.Extensions.VoiceToText"

PASTE_DELAY_MS = 150  # lets the XWayland clipboard sync before Ctrl+V

# Windows window classes; the GNOME extension keeps its own list.
TERMINAL_CLASSES = {
    "consolewindowclass", "cascadia_hosting_window_class", "virtualconsoleclass",
    "mintty", "org.gnome.console", "org.gnome.terminal", "org.gnome.ptyxis",
    "gnome-terminal-server", "kitty", "alacritty", "foot",
}
# Windows desktop and taskbar: clicking there has nowhere to paste.
NON_APP_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd"}


def is_terminal(window_class: str) -> bool:
    return window_class.lower() in TERMINAL_CLASSES


def is_wayland() -> bool:
    return sys.platform == "linux" and bool(os.environ.get("WAYLAND_DISPLAY"))


_is_wayland = is_wayland


def _call_extension(method: str):
    """Boolean reply from the GNOME extension, or None when it is not there."""
    from PySide6.QtDBus import QDBus, QDBusConnection, QDBusMessage

    message = QDBusMessage.createMethodCall(DBUS_SERVICE, DBUS_PATH, DBUS_INTERFACE, method)
    # BlockWithGui: the target may ask this process for the clipboard meanwhile.
    reply = QDBusConnection.sessionBus().call(message, QDBus.CallMode.BlockWithGui, 1000)
    if reply.type() != QDBusMessage.MessageType.ReplyMessage:
        return None
    return bool(reply.arguments()[0])


class ExtensionEscape(QObject):
    """Esc during a recording, grabbed by the GNOME extension. Silent without it."""

    def __init__(self, on_escape):
        super().__init__()
        from PySide6.QtDBus import QDBusConnection

        self._on_escape = on_escape
        self._bus = QDBusConnection.sessionBus()
        self._bus.connect(DBUS_SERVICE, DBUS_PATH, DBUS_INTERFACE, "EscapePressed",
                          self, SLOT("escape_pressed()"))

    @Slot()
    def escape_pressed(self):
        self._on_escape()

    def set_recording(self, recording: bool):
        from PySide6.QtDBus import QDBusMessage

        message = QDBusMessage.createMethodCall(DBUS_SERVICE, DBUS_PATH, DBUS_INTERFACE, "SetRecording")
        message.setArguments([recording])
        self._bus.send(message)


def _window_class_under_pointer() -> str:
    """Class of the top-level window under the pointer; only known on Windows."""
    if sys.platform != "win32":
        return ""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    point = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(point))
    window = user32.GetAncestor(user32.WindowFromPoint(point), 2)  # GA_ROOT
    name = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(window, name, 256)
    return name.value


def _send_click_and_paste(with_shift: bool):
    from pynput import keyboard, mouse

    mouse.Controller().click(mouse.Button.left)
    time.sleep(0.05)  # let the clicked window take focus
    keys = keyboard.Controller()
    # On Windows a character is typed as text, which is not a shortcut: use the key code.
    v = keyboard.KeyCode.from_vk(0x56) if sys.platform == "win32" else "v"
    modifiers = [keyboard.Key.ctrl] + ([keyboard.Key.shift] if with_shift else [])
    with keys.pressed(*modifiers):
        keys.press(v)
        keys.release(v)


class TextInjector:
    @staticmethod
    def paste_at_pointer(pill: QWidget) -> str:
        """Click under the pointer and paste: "pasted", "skipped" or "unavailable"."""
        try:
            if _is_wayland():
                reply = _call_extension("Paste")
                if reply is None:
                    return "unavailable"
                return "pasted" if reply else "skipped"
            if pill.isVisible() and pill.frameGeometry().contains(QCursor.pos()):
                return "skipped"
            window_class = _window_class_under_pointer()
            if window_class in NON_APP_CLASSES:
                return "skipped"
            _send_click_and_paste(is_terminal(window_class))
            return "pasted"
        except Exception as e:
            print(f"[TextInjector] Paste failed: {e}", flush=True)
            return "unavailable"

    @staticmethod
    def copy_to_clipboard(text: str) -> bool:
        """Copy text to clipboard using native Qt Clipboard."""
        if not text:
            return False

        try:
            app = QApplication.instance()
            if app:
                clipboard = app.clipboard()
                clipboard.setText(text, QClipboard.Mode.Clipboard)
                clipboard.setText(text, QClipboard.Mode.Selection)
                preview = text[:40]
                print(
                    f"[TextInjector] Copied: \"{preview}...\"",
                    flush=True
                )

                return True
        except Exception as e:
            print(f"[TextInjector] Qt Clipboard error: {e}", flush=True)

        return False
