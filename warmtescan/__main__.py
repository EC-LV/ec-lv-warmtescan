import sys


def cli_report(folder: str) -> int:
    """Rapport maken zonder venster: EC-LV-Warmtescan --rapport <projectmap>"""
    from pathlib import Path
    from .project import Project
    from .report import export
    from .thermal import ImageCache
    prj = Project.load(Path(folder))
    pdf, docx = export(prj, ImageCache(), progress=lambda i, n, m: print(f"{i:3d}% {m}", flush=True))
    print(pdf)
    print(docx)
    return 0


def _log_dir():
    from pathlib import Path
    import os
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    d = Path(base) / "EC-LV Warmtescan"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _setup_windows_start():
    """Gestart via de snelkoppeling (pythonw): geen console, dus fouten naar een logbestand,
    en een eigen taakbalk-id zodat het EC-LV-icoon in de taakbalk komt in plaats van dat van Python."""
    if sys.stderr is None or sys.stdout is None:
        try:
            log = open(_log_dir() / "warmtescan.log", "a", encoding="utf-8", buffering=1)
            sys.stderr = log
            sys.stdout = log
        except OSError:
            pass
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ECLV.Warmtescan")
        except Exception:
            pass


def _install_excepthook():
    """Onverwachte fout: in het logbestand zetten en de gebruiker een melding tonen in plaats van stil te stoppen."""
    import traceback
    from datetime import datetime

    def hook(exc_type, exc, tb):
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        try:
            with open(_log_dir() / "warmtescan.log", "a", encoding="utf-8") as f:
                f.write(f"\n--- {datetime.now():%Y-%m-%d %H:%M:%S} ---\n{text}")
        except OSError:
            pass
        try:
            from PySide6.QtWidgets import QApplication, QMessageBox
            if QApplication.instance():
                QMessageBox.critical(None, "EC-LV Warmtescan",
                                     f"Er ging iets mis:\n{exc}\n\nDe details staan in:\n"
                                     f"{_log_dir() / 'warmtescan.log'}\n\nUw werk wordt automatisch bewaard; "
                                     "sla voor de zekerheid op en start het programma zo nodig opnieuw.")
        except Exception:
            pass
    sys.excepthook = hook


def main():
    if len(sys.argv) > 2 and sys.argv[1] == "--rapport":
        sys.exit(cli_report(sys.argv[2]))
    _setup_windows_start()
    _install_excepthook()
    import os
    from .gui.main_window import MainWindow, ui_scale_setting
    scale = ui_scale_setting()
    # Hele programma vergroten (tekst, knoppen, beelden); moet vóór QApplication gezet worden.
    if scale != 1.0:
        os.environ["QT_SCALE_FACTOR"] = f"{scale:g}"
    else:
        os.environ.pop("QT_SCALE_FACTOR", None)
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QIcon
    from .thermal import ASSETS

    app = QApplication(sys.argv)
    app.setApplicationName("EC-LV Warmtescan")
    app.setOrganizationName("EC-LV")
    from . import branding
    icon = branding.icon_png()
    if icon.exists():
        app.setWindowIcon(QIcon(str(icon)))
    w = MainWindow()
    avail = app.primaryScreen().availableGeometry() if app.primaryScreen() else None
    if avail is not None and (avail.width() < 1300 or avail.height() < 860):
        w.showMaximized()   # vergroot programma op een kleiner scherm: gebruik het hele scherm
    else:
        w.show()
    if len(sys.argv) > 1:
        from pathlib import Path
        w.load_project(Path(sys.argv[1]))
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
