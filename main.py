"""MUSIC STUDIO – ponto de entrada.

    python main.py              abre a aplicação
    python main.py --selftest   gera 8 s de cada ambiente e valida MP3/WAV (sem interface)
"""
from __future__ import annotations

import logging
import sys
import traceback


def _setup_logging() -> None:
    from settings import config_dir

    logging.basicConfig(
        filename=str(config_dir() / "music_studio.log"), level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s", encoding="utf-8")


def main(argv: list[str]) -> int:
    _setup_logging()
    if "--selftest" in argv:
        import selftest
        try:
            return selftest.run([a for a in argv if not a.startswith("--")])
        except Exception:  # noqa: BLE001
            logging.error("Selftest falhou: %s", traceback.format_exc())
            return 1
    import os
    from settings import Settings as _S
    if sys.platform == "win32":
        os.environ.setdefault("QT_MEDIA_BACKEND", _S.load().audio_backend)
    try:
        from PySide6.QtWidgets import QApplication, QMessageBox
    except ImportError as exc:
        print("PySide6 não está instalado. Execute install.bat.\n", exc)
        return 2

    from settings import Settings
    from interface import MainWindow, build_qss, make_icon

    app = QApplication(argv)
    app.setApplicationName("Music Studio")
    app.setStyle("Fusion")
    cfg = Settings.load()
    app.setStyleSheet(build_qss(cfg.ui_scale))
    app.setWindowIcon(make_icon())

    def excepthook(et, ev, tb):
        logging.error("Exceção não tratada:\n%s", "".join(traceback.format_exception(et, ev, tb)))
        QMessageBox.critical(None, "Music Studio", f"Ocorreu um erro inesperado:\n{ev}\n\n(Detalhes em music_studio.log)")

    sys.excepthook = excepthook
    win = MainWindow(Settings.load())
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
