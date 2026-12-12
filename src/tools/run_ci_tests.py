"""Diagnostico temporario CI: cada subchecagem falha = 1 anotacao."""
import os, sys
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.getcwd())
from PySide6.QtWidgets import QApplication, QWidget
app = QApplication.instance() or QApplication([])
fails = []
def check(name, fn):
    try:
        fn(); print("OK", name)
    except Exception as e:
        fails.append(name); print("FAIL", name, repr(e))
        print(f"::error title=diag::{name} {e!r}")

screen = app.primaryScreen()
avail = screen.availableGeometry() if screen else None
check("screen_exists", lambda: (_ for _ in ()).throw(AssertionError("none")) if screen is None else None)
check("avail_w_gt_100", lambda: (_ for _ in ()).throw(AssertionError(avail.width())) if not avail or avail.width() <= 100 else None)
check("avail_h_gt_100", lambda: (_ for _ in ()).throw(AssertionError(avail.height())) if not avail or avail.height() <= 100 else None)

from src.widget.base.editor_layout import fit_window_to_screen
w = QWidget(); w.setMinimumSize(2000, 1500)
fit_window_to_screen(w, 3000, 2000)
a = w.screen().availableGeometry()
check("fit_width", lambda: (_ for _ in ()).throw(AssertionError((w.width(), a.width()))) if w.width() > a.width() else None)
check("fit_height", lambda: (_ for _ in ()).throw(AssertionError((w.height(), a.height()))) if w.height() > a.height() else None)
check("fit_x", lambda: (_ for _ in ()).throw(AssertionError((w.x(), a.x()))) if w.x() < a.x() else None)
check("fit_y", lambda: (_ for _ in ()).throw(AssertionError((w.y(), a.y()))) if w.y() < a.y() else None)
check("fit_right", lambda: (_ for _ in ()).throw(AssertionError((w.x()+w.width(), a.right()))) if w.x()+w.width() > a.right()+1 else None)
check("fit_bottom", lambda: (_ for _ in ()).throw(AssertionError((w.y()+w.height(), a.bottom()))) if w.y()+w.height() > a.bottom()+1 else None)
print("avail", avail, "widget", w.width(), w.height(), w.x(), w.y(), "min", w.minimumSize())
raise SystemExit(1 if fails else 0)
