"""Progress window for `voice-to-text --download-model`, which the Windows installer runs."""
import os
import threading

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox, QProgressDialog

from src.db.database import DatabaseManager
from src.engine.stt_engine import ModelManager


def run_download_dialog() -> int:
    app = QApplication.instance() or QApplication([])
    app.setQuitOnLastWindowClosed(False)
    model = DatabaseManager().get_setting("model_size", "large-v3-turbo")

    dialog = QProgressDialog(
        f"Baixando o modelo de voz ({model}).\n"
        "São cerca de 1,6 GB no modelo padrão e isso só acontece uma vez.",
        "Pular", 0, 100,
    )
    dialog.setWindowTitle("Voice to Text")
    dialog.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
    dialog.setMinimumWidth(420)
    dialog.setAutoClose(False)
    dialog.setAutoReset(False)
    # Download threads are joined on a normal exit, so skipping must end the process.
    def skip():
        os._exit(0)

    dialog.canceled.connect(skip)

    result = {"percent": 0, "error": None}

    def download():
        try:
            ModelManager.download(model, lambda percent: result.update(percent=percent))
        except Exception as error:
            result["error"] = str(error)

    thread = threading.Thread(target=download, daemon=True)

    def poll():
        dialog.setValue(result["percent"])
        if not thread.is_alive():
            dialog.canceled.disconnect(skip)  # quit() closes the window, which emits canceled
            timer.stop()
            app.quit()

    timer = QTimer()
    timer.timeout.connect(poll)
    thread.start()
    timer.start(200)
    dialog.show()
    app.exec()
    dialog.hide()

    if result["error"]:
        QMessageBox.warning(
            None, "Voice to Text",
            f"{result['error']}\n\nA instalação continua e o app tenta baixar de novo ao abrir.",
        )
        return 1
    return 0
