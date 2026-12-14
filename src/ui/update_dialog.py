"""Tell the user about a new release and, if they ask for it, install it."""
import threading

from PySide6.QtCore import QObject, Qt, QTimer, Signal, Slot
from PySide6.QtWidgets import QMessageBox, QProgressDialog

from src.utils import updater


class Updater(QObject):
    found = Signal(object)

    def __init__(self, pill, is_busy, quit_app):
        super().__init__()
        self.pill, self.is_busy, self.quit_app = pill, is_busy, quit_app
        self.release = self.dialog = self.thread = None
        self.cancel = threading.Event()
        self.result = {}
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._poll)
        self.found.connect(self._offer)

    def check(self):
        """Look for a newer release without holding up the start of the app."""
        version = updater.installed_version()
        if not version:
            return

        def run():
            # The installer of the version now running is no longer needed.
            updater.remove_installers(up_to=updater.parse_version(version))
            release = updater.newer_release(version)
            if release:
                self.found.emit(release)

        threading.Thread(target=run, daemon=True).start()

    @Slot(object)
    def _offer(self, release):
        self.release = release
        size = release.size / 1e9
        self.pill.add_update_action(f"Atualizar para {release.version} ({size:.1f} GB)", self.start)
        self.pill.notify(f"Versão {release.version} disponível. Abra o menu do app para atualizar.")

    def start(self):
        if self.dialog is not None:
            self.dialog.raise_()
            return
        self.cancel = threading.Event()
        self.result = result = {"percent": 0}
        release, cancel = self.release, self.cancel
        self.dialog = QProgressDialog(f"Baixando a versão {release.version}…", "Cancelar", 0, 100)
        self.dialog.setWindowTitle("Voice to Text")
        self.dialog.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
        self.dialog.setMinimumWidth(420)
        self.dialog.setAutoClose(False)
        self.dialog.setAutoReset(False)
        self.dialog.canceled.connect(self._cancel)

        def run():
            try:
                result["path"] = updater.download(
                    release, lambda percent: result.update(percent=percent), cancel.is_set)
            except Exception as error:
                result["error"] = str(error)

        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()
        self.dialog.show()
        self.timer.start(200)

    def _cancel(self):
        self.cancel.set()
        self._close()

    def _close(self):
        self.timer.stop()
        if self.dialog is not None:
            self.dialog.canceled.disconnect(self._cancel)  # closing emits canceled
            self.dialog.close()
            self.dialog.deleteLater()
            self.dialog = None

    def _poll(self):
        self.dialog.setValue(self.result["percent"])
        if self.thread.is_alive():
            return
        if "error" in self.result:
            message = self.result["error"]
            self._close()
            QMessageBox.warning(None, "Voice to Text", message)
        elif self.is_busy():
            self.dialog.setLabelText("Instalando assim que a gravação atual terminar…")
        else:
            path = self.result["path"]
            self._close()
            try:
                updater.launch_installer(path)
            except OSError as error:
                QMessageBox.warning(None, "Voice to Text", f"Não foi possível abrir o instalador. {error}")
                return
            self.quit_app()
