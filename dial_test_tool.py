"""Polaris Dial Test Tool - PyQt5 desktop app.

Flow: Open bench popup -> Meter check -> Test points (Start test -> initial read
-> bench popup -> timer -> final read -> result, repeat) -> Report -> Export Excel.
Run:  python dial_test_tool.py
"""
import logging
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

from PyQt5.QtCore import QEvent, QPoint, QPointF, QPropertyAnimation, QRect, QVariantAnimation, QRectF, QSize, Qt, QThread, QTimer, QUrl, pyqtSignal
from PyQt5.QtGui import (QColor, QDesktopServices, QFont, QIcon, QIntValidator, QKeySequence, QPainter, QPainterPath,
                         QPen, QPixmap)
from PyQt5.QtWidgets import (
    QGraphicsDropShadowEffect, QProgressBar, QStyle, QStyledItemDelegate,
    QAbstractItemView, QApplication, QButtonGroup, QCheckBox, QComboBox, QDialog,
    QDoubleSpinBox, QFrame,
    QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMainWindow, QMessageBox, QPushButton, QStackedWidget,
    QShortcut, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from dial_core import (APP_VERSION, ALLOWED_DIP_MINUTES, RELAY_MODES, BASE_DIR, REPORT_DIR, detect_com_ports, bench_ready_check, test_fits_dip, dip_window, compute_dosage, DOSAGE_KEYS, DOSAGE_LABELS, REGISTERS, Meter,
                       Session, TPResult, checked_regs, difference, errors, md_uses_final,
                       is_num, load_json, meter_verdict)
import config
from log_setup import log_config, setup_logging
from meter_io import make_io
from report_writer import write_report

C_PASS, C_FAIL = QColor("#c8e6c9"), QColor("#ffcdd2")
C_RUN, C_NEU = QColor("#e3f0fd"), QColor("#eceff1")
C_PART = QColor("#ffe0b2")        # Connected = Partial: the meter answered, but not every data item could be read

QSS = """
QMainWindow, QDialog { background:#f0f4f8; }
QWidget { font-family:'Segoe UI'; font-size:8.5pt; color:#1a2332; }
#hdr { background:#0d47a1; }
#hdr QLabel { color:#ffffff; }
#title { font-size:13pt; font-weight:bold; }
#session { color:#e3f0fd; font-size:8.5pt; background:rgba(255,255,255,0.16); border-radius:10px; padding:3px 12px; }
QFrame#hdrDivider { background:rgba(255,255,255,0.35); border:none; }
QLabel[chip="1"] { border-radius:4px; padding:2px 8px; font-size:9pt; background:rgba(255,255,255,0.12); color:#c5d5f0; }
QLabel[chip="on"] { border-radius:4px; padding:2px 8px; font-size:9pt; background:#1976d2; color:#ffffff; }
QLabel[chip="done"] { border-radius:4px; padding:2px 8px; font-size:9pt; background:#2e7d32; color:#ffffff; }
QPushButton { background:#ffffff; border:1px solid #c3cdd9; border-radius:5px; padding:6px 14px; }
QPushButton:hover { background:#e9eff6; }
QPushButton:disabled { color:#a0aab6; background:#f4f6f9; border-color:#dde3ec; }
QPushButton#primary { background:#1976d2; color:#fff; border:none; font-weight:bold; }
QPushButton#primary:hover { background:#1565c0; }
QPushButton#start { background:#2e7d32; color:#fff; border:none; font-weight:bold; }
QPushButton#start:disabled { background:#7fa883; color:#e8f0e8; }
QPushButton#stop { background:#c62828; color:#fff; border:none; font-weight:bold; }
QPushButton#stop:disabled { background:#c99a9a; color:#f5e9e9; }
QPushButton[seg="1"] { border-radius:0; padding:4px 12px; }
QPushButton[seg="1"]:checked { background:#1976d2; color:#fff; border-color:#1976d2; }
QFrame#card { background:#ffffff; border:1px solid #dde3ec; border-radius:8px; }
QFrame#tile { background:#f4f7fb; border:1px solid #dde3ec; border-radius:6px; }
QLabel#tileVal { font-family:Consolas; font-size:11pt; font-weight:bold; color:#1976d2; }
QLabel#tileLbl, QLabel#muted { color:#6b7c93; font-size:9pt; }
QLabel#timer { font-family:Consolas; font-size:26pt; font-weight:bold; color:#1976d2; }
QLabel#h2 { font-size:11pt; font-weight:bold; }
QLabel#err { color:#c62828; }
QTableWidget { background:#fff; border:1px solid #dde3ec; gridline-color:#e6ebf1; }
QHeaderView::section { background:#0d47a1; color:#fff; padding:4px; border:none; font-weight:bold; }
QListWidget { background:#fff; border:1px solid #dde3ec; border-radius:6px; }
QListWidget::item { padding:7px 6px; border-bottom:1px solid #eef1f5; }
QListWidget::item:selected { background:#e3f0fd; color:#0d47a1; }
QListWidget, QTableWidget { outline:0; }
QTableWidget { selection-background-color:#e3f0fd; selection-color:#0d47a1; }
QLineEdit { background:#ffffff; border:1px solid #c3cdd9; border-radius:5px; padding:5px 8px; }
QLineEdit:focus { border:1px solid #1976d2; }
QComboBox { background:#ffffff; border:1px solid #c3cdd9; border-radius:5px; padding:5px 8px; }
QComboBox::drop-down { border:none; width:28px; }
QComboBox::down-arrow { image:url(ARROW_URL); width:12px; height:8px; }
QComboBox:hover { border:1px solid #1976d2; }
QComboBox:disabled { background:#f4f6f9; color:#a0aab6; border-color:#dde3ec; }
QComboBox QAbstractItemView { background:#ffffff; border:1px solid #c3cdd9; selection-background-color:#e3f0fd; selection-color:#0d47a1; outline:0; }
QLineEdit:disabled { background:#f4f6f9; color:#a0aab6; border-color:#dde3ec; }
QFrame#panel { background:#f4f7fb; border:1px solid #dde3ec; border-radius:8px; }
QLabel#h3 { font-size:10pt; font-weight:bold; }
QLabel#status { border-radius:6px; padding:8px 12px; background:#e3f0fd; color:#0d47a1; border:1px solid #bbdefb; }
QLabel#status[level="ok"] { background:#e8f5e9; color:#1b5e20; border:1px solid #c8e6c9; }
QLabel#status[level="warn"] { background:#fff8e1; color:#7a5c00; border:1px solid #ffe082; }
QLabel#status[level="err"] { background:#ffebee; color:#b71c1c; border:1px solid #ffcdd2; }
QFrame#drawer { background:#ffffff; border-right:1px solid #c3cdd9; }
QFrame#drawerLine { background:#e3e8ef; border:none; }
QFrame#drawerHead { background:#0d47a1; border:none; }
QFrame#drawerHead QLabel { color:#ffffff; background:transparent; }
QLabel#drawerSub { color:#c5d5f0; font-size:8.5pt; }
QPushButton#drawerClose { background:transparent; border:none; color:#ffffff; font-size:13pt; padding:2px 8px; border-radius:6px; }
QPushButton#drawerClose:hover { background:rgba(255,255,255,0.18); }
QLabel#targetStrip { background:#eaf1fb; border:1px solid #cfe0f7; border-radius:8px; padding:7px 12px; color:#0d47a1; font-weight:bold; }
QFrame#setCard { background:#ffffff; border:1px solid #dde3ec; border-radius:10px; }
QFrame#setCard QLabel { background:transparent; border:none; }
QLabel#setIcon { background:#eaf1fb; border-radius:15px; color:#0d47a1; font-size:11pt; }
QLabel#curVal { background:#f1f4f8; border-radius:9px; padding:1px 9px; color:#44546a; font-size:8pt; font-weight:bold; }
QFrame#drawerFoot { background:#f7f9fc; border-top:1px solid #e3e8ef; border-bottom-right-radius:0; }
QPushButton#iconbtn { border:none; background:transparent; font-size:12pt; padding:2px 8px; color:#516278; }
QPushButton#iconbtn:hover { background:#e9eff6; }
#testpage QPushButton[seg="1"] { background:transparent; border:none; border-bottom:3px solid transparent; border-radius:0; padding:8px 18px; color:#6b7c93; font-weight:bold; }
#testpage QPushButton[seg="1"]:hover { color:#1976d2; background:#f4f7fb; }
#testpage QPushButton[seg="1"]:checked { color:#0d47a1; border-bottom:3px solid #1976d2; background:transparent; }
#testpage QPushButton[flt="1"] { background:#eef2f7; border:none; border-radius:12px; padding:4px 12px; color:#516278; font-weight:bold; }
#testpage QPushButton[flt="1"]:hover { background:#e1e8f1; }
#testpage QPushButton[flt="1"]:checked { background:#0d47a1; color:#ffffff; }
#testpage QFrame#tile { background:#ffffff; border:1px solid #dde3ec; border-top:4px solid #1976d2; border-radius:10px; }
#testpage QFrame#tile[accent="kwh"] { border-top-color:#1976d2; }
#testpage QFrame#tile[accent="kvah"] { border-top-color:#7b1fa2; }
#testpage QFrame#tile[accent="kvarh"] { border-top-color:#00897b; }
#testpage QFrame#tile[accent="md_kw"] { border-top-color:#ef6c00; }
#testpage QFrame#tile[accent="md_kva"] { border-top-color:#c2185b; }
#testpage QFrame#tile[accent="limit"] { border-top-color:#607d8b; background:#f7f9fc; }
#testpage QLabel#tileVal { font-size:18pt; border:none; color:#0d47a1; background:transparent; }
#testpage QLabel#tileLbl { font-size:8pt; font-weight:bold; border:none; color:#6b7c93; background:transparent; }
#testpage QLabel#eyebrow { font-size:7.5pt; font-weight:bold; color:#6b7c93; letter-spacing:1px; }
#testpage QLabel#h2 { font-size:13pt; }
#testpage QLabel#chip { background:#f1f4f8; border:1px solid #e1e7ef; border-radius:10px; padding:2px 10px; color:#44546a; font-size:8.5pt; }
#testpage QLabel#chipSt { border-radius:10px; padding:2px 10px; font-weight:bold; font-size:8.5pt; background:#eceff3; color:#5b6877; }
#testpage QLabel#chipSt[st="Running"] { background:#dbeafe; color:#0d47a1; }
#testpage QLabel#chipSt[st="Done"] { background:#dff3e1; color:#1b5e20; }
#testpage QLabel#chipSt[st="Stopped"] { background:#ffe9d2; color:#b34700; }
#testpage QLabel#timer { font-size:24pt; color:#0d47a1; background:#e8f1fd; border:1px solid #bbdefb; border-radius:10px; padding:4px 18px 4px 46px; }
#testpage QTableWidget { alternate-background-color:#f7f9fc; border-radius:6px; gridline-color:#e9eef4; }
#testpage QHeaderView::section { padding:6px 4px; border-right:1px solid #1a57b5; }
QToolTip { background:#1a2332; color:#ffffff; border:1px solid #1a2332; border-radius:4px; padding:5px 10px; font-family:'Segoe UI'; font-size:9pt; font-weight:normal; }
"""


def asset_path(name):
    """assets/<name>: next to the tool, or - in the PyInstaller exe - inside the bundle (sys._MEIPASS) or next to the exe"""
    for root in (getattr(sys, "_MEIPASS", None), BASE_DIR, os.path.dirname(os.path.abspath(__file__))):
        if root:
            p = os.path.join(root, "assets", name)
            if os.path.exists(p):
                return p
    return os.path.join(BASE_DIR, "assets", name)


def app_stylesheet():
    """QSS with the dropdown arrow: a small triangle is drawn into a png (a stylesheet cannot draw one) and used
    for every dropdown (bench, channel, direction, ...). Needs the QApplication to exist."""
    from PyQt5.QtGui import QPainter, QPolygonF
    from PyQt5.QtCore import QPointF
    import tempfile
    pm = QPixmap(12, 8)
    pm.fill(Qt.transparent)
    qp = QPainter(pm)
    qp.setRenderHint(QPainter.Antialiasing)
    qp.setPen(Qt.NoPen)
    qp.setBrush(QColor("#516278"))
    qp.drawPolygon(QPolygonF([QPointF(1, 1.5), QPointF(11, 1.5), QPointF(6, 6.8)]))
    qp.end()
    path = os.path.join(tempfile.gettempdir(), "dial_test_arrow.png")
    if not pm.save(path, "PNG"):
        logging.warning("could not write the dropdown arrow image, dropdowns show no arrow")
    return QSS.replace("ARROW_URL", path.replace("\\", "/"))


# ======================================================================= helpers
class Job(QThread):
    """Runs fn(item, emit) for every item in parallel; emit(...) reaches the UI thread."""
    progress = pyqtSignal(object)
    batch_size = 24       # meters processed in parallel; "batch_size" in config.json overrides it (see apply_batch_size)

    def __init__(self, fn, items, tag):
        super().__init__()
        self.fn, self.items, self.tag = fn, list(items), tag

    def run(self):
        with ThreadPoolExecutor(max_workers=max(1, min(self.batch_size, len(self.items)))) as ex:
            for f in [ex.submit(self._one, it) for it in self.items]:
                f.result()

    def _one(self, it):
        try:
            self.fn(it, lambda *a: self.progress.emit((self.tag,) + a))
        except Exception as e:  # noqa: BLE001
            self.progress.emit((self.tag, "error", it, str(e)))


def apply_batch_size(cfg):
    """How many meters are processed in parallel: "batch_size" from config.json when that key is present
    (and a whole number >= 1), otherwise the default of 24."""
    default = Job.batch_size
    if "batch_size" in cfg:
        try:
            n = int(cfg["batch_size"])
            if n < 1:
                raise ValueError
            Job.batch_size = n
            logging.info(f"batch size {n} (from config.json)")
            return
        except (TypeError, ValueError):
            logging.warning(f"config.json batch_size {cfg['batch_size']!r} is not a whole number >= 1, "
                            f"using the default {default}")
    logging.info(f"batch size {Job.batch_size} (default)")


def item(text, bg=None, bold=False, align=Qt.AlignCenter):
    it = QTableWidgetItem("" if text is None else str(text))
    it.setTextAlignment(align)
    if bg is not None:
        it.setBackground(bg)
    if bold:
        f = it.font()
        f.setBold(True)
        it.setFont(f)
    return it


def card():
    f = QFrame()
    f.setObjectName("card")
    return f


def tile(label, value="", margins=(8, 4, 8, 4)):
    f = QFrame()
    f.setObjectName("tile")
    v = QVBoxLayout(f)
    v.setContentsMargins(*margins)
    v.setSpacing(0)
    a = QLabel(label)
    a.setObjectName("tileLbl")
    b = QLabel(value)
    b.setObjectName("tileVal")
    v.addWidget(a)
    v.addWidget(b)
    f.val = b
    return f


def fmt4(v):
    return f"{v:.4f}" if is_num(v) else "NA"


def ask(parent, title, text):
    return QMessageBox.question(parent, title, text, QMessageBox.Yes | QMessageBox.No,
                                QMessageBox.No) == QMessageBox.Yes


# ======================================================================= popups
class OpenBenchDialog(QDialog):
    def __init__(self, cfg, last=None):
        super().__init__()
        self.setWindowTitle("Open bench")
        self.setMinimumWidth(340)
        v = QVBoxLayout(self)
        h = QLabel("Open bench")
        h.setObjectName("h2")
        v.addWidget(h)

        v.addWidget(QLabel("Operator name"))
        self.op = QLineEdit(last.operator if last else "")
        self.op.setPlaceholderText("Enter your name")
        v.addWidget(self.op)

        v.addWidget(QLabel("Bench number"))
        self.bench = QComboBox()
        self.bench.addItem("Select bench")
        self.bench.addItems(cfg["benches"])
        if last:
            self.bench.setCurrentText(last.bench)
        v.addWidget(self.bench)

        v.addWidget(QLabel("Bench type"))
        seg = QHBoxLayout()
        seg.setSpacing(0)
        self.grp = QButtonGroup(self)
        # for t in ("1P", "3P"):          # 3P is not part of the 1P release
        for t in ("1P",):
            b = QPushButton(t)
            b.setCheckable(True)
            b.setProperty("seg", "1")
            b.setChecked(t == (last.bench_type if last else "1P"))
            self.grp.addButton(b)
            seg.addWidget(b)
        seg.addStretch()
        v.addLayout(seg)

        self.err = QLabel("")
        self.err.setObjectName("err")
        v.addWidget(self.err)
        go = QPushButton("Open bench")
        go.setObjectName("primary")
        go.clicked.connect(self._go)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(go)
        v.addLayout(row)
        self.op.textChanged.connect(lambda: self.err.setText(""))
        self.bench.currentIndexChanged.connect(lambda: self.err.setText(""))

    def _go(self):
        if not self.op.text().strip():
            self.err.setText("Enter operator name first")
        elif self.bench.currentIndex() == 0:
            self.err.setText("Select a bench number")
        else:
            self.accept()

    def values(self):
        return self.op.text().strip(), self.bench.currentText(), self.grp.checkedButton().text()


class BenchDialog(QDialog):
    def __init__(self, parent, tp, dip):
        super().__init__(parent)
        self.dip = dip
        self.test_minutes = float(tp["test_minutes"])
        self.setWindowTitle("Set bench")
        self.setMinimumWidth(380)
        v = QVBoxLayout(self)
        h = QLabel("Set bench")
        h.setObjectName("h2")
        v.addWidget(h)
        sub = QLabel(tp["name"])
        sub.setObjectName("muted")
        v.addWidget(sub)
        g = QGridLayout()
        vals = [("Channel", "Phase (A)" if tp["channel"] == "A" else "Neutral (B)"),
                ("Direction", tp["direction"]), ("Voltage", tp["voltage"]),
                ("Current", tp["current"]), ("PF", tp["pf"]), ("Duration (DIP)", f"{dip:g} min")]
        for i, (a, b) in enumerate(vals):
            g.addWidget(tile(a, b), i // 3, i % 3)
        v.addLayout(g)
        note = QLabel("The initial reading has been taken. Set the bench to these values and switch it on, "
                      "then press Bench ready. The test time plus 1 minute must still fit in the current DIP "
                      "period, otherwise the test is invalid and has to be restarted.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        v.addWidget(note)
        self.hint = QLabel()                  # live: is Bench ready still valid in the current DIP period?
        self.hint.setWordWrap(True)
        v.addWidget(self.hint)
        self._clock = QTimer(self)
        self._clock.timeout.connect(self._refresh_hint)
        self.finished.connect(self._clock.stop)
        self._clock.start(1000)
        self._refresh_hint()
        row = QHBoxLayout()
        row.addStretch()
        stop = QPushButton("Stop test")
        stop.clicked.connect(self.reject)
        ok = QPushButton("Bench ready")
        ok.setObjectName("primary")
        ok.clicked.connect(self.accept)
        row.addWidget(stop)
        row.addWidget(ok)
        v.addLayout(row)

    def _refresh_hint(self):
        ok, start, end, latest = bench_ready_check(datetime.now(), self.dip, self.test_minutes)
        if ok:
            self.hint.setText(f"DIP period {start:%H:%M:%S} - {end:%H:%M:%S} · test time {self.test_minutes:g} min + 1 min · "
                              f"press Bench ready before {latest:%H:%M:%S}")
            self.hint.setStyleSheet("color:#2e7d32;")
        else:
            self.hint.setText(f"Too late for the DIP period {start:%H:%M:%S} - {end:%H:%M:%S} · "
                              f"Bench ready is valid again from {end:%H:%M:%S} (next period)")
            self.hint.setStyleSheet("color:#c62828; font-weight:bold;")


class IssuesDialog(QDialog):
    """All COM port problems of the Meter check in a scrollable table (48 ports -> a short banner + this list).
    issues = [(port, severity 'err'/'warn', text)]"""
    def __init__(self, parent, issues):
        super().__init__(parent)
        self.setWindowTitle("COM port issues")
        self.resize(760, 480)
        v = QVBoxLayout(self)
        n_err = sum(1 for _, sev, _ in issues if sev == "err")
        h = QLabel(f"{len(issues)} issue(s) · {n_err} blocking, {len(issues) - n_err} warning")
        h.setObjectName("h2")
        v.addWidget(h)
        groups = {}                                     # same message on many ports -> one summary line
        for port, sev, txt in issues:
            groups.setdefault(txt, []).append(port)
        summ = QLabel("\n".join(f"{len(ps)} × {t}" for t, ps in sorted(groups.items(), key=lambda kv: -len(kv[1]))))
        summ.setObjectName("muted")
        summ.setWordWrap(True)
        v.addWidget(summ)
        t = QTableWidget(len(issues), 3)
        t.setHorizontalHeaderLabels(["COM port", "Type", "Issue"])
        t.verticalHeader().setVisible(False)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.setAlternatingRowColors(True)
        t.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        t.setColumnWidth(0, 90)
        t.setColumnWidth(1, 90)
        for r, (port, sev, txt) in enumerate(issues):
            t.setItem(r, 0, item(port, bold=True))
            t.setItem(r, 1, item("Blocking" if sev == "err" else "Warning", C_FAIL if sev == "err" else QColor("#fff3e0")))
            t.setItem(r, 2, item(txt, align=Qt.AlignLeft | Qt.AlignVCenter))
        v.addWidget(t, 1)
        self._text = "\n".join(f"{port}\t{'Blocking' if sev == 'err' else 'Warning'}\t{txt}" for port, sev, txt in issues)
        row = QHBoxLayout()
        cp = QPushButton("Copy to clipboard")
        cp.clicked.connect(lambda: QApplication.clipboard().setText(self._text))
        close = QPushButton("Close")
        close.setObjectName("primary")
        close.clicked.connect(self.accept)
        row.addWidget(cp)
        row.addStretch()
        row.addWidget(close)
        v.addLayout(row)


# ======================================================================= pages
class SettingsDrawer(QWidget):
    """Left off-canvas of the Meter check page: slides in over the page with a dimmed background.
    Closes with its X button, the Esc key or a click on the dimmed area. Put the content in self.body (a layout)."""
    WIDTH = 340

    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self._closing = False
        self.hide()
        self.panel = QFrame(self)
        self.panel.setObjectName("drawer")
        self.on_open = None                    # optional callback: refresh the drawer info each time it opens
        outer = QVBoxLayout(self.panel)         # header band | content | footer
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.head = QFrame()
        self.head.setObjectName("drawerHead")
        self.head_lay = QHBoxLayout(self.head)
        self.head_lay.setContentsMargins(18, 14, 12, 14)
        outer.addWidget(self.head)
        content = QWidget()
        self.body = QVBoxLayout(content)
        self.body.setContentsMargins(16, 14, 16, 12)
        self.body.setSpacing(12)
        outer.addWidget(content, 1)
        self.foot = QFrame()
        self.foot.setObjectName("drawerFoot")
        self.foot_lay = QHBoxLayout(self.foot)
        self.foot_lay.setContentsMargins(16, 10, 16, 10)
        outer.addWidget(self.foot)
        self.anim = QPropertyAnimation(self.panel, b"pos", self)
        self.anim.setDuration(180)
        self.anim.finished.connect(self._anim_done)
        page.installEventFilter(self)
        QShortcut(QKeySequence(Qt.Key_Escape), page, self.close_drawer, context=Qt.WidgetWithChildrenShortcut)

    def eventFilter(self, obj, ev):
        if obj is self.page and ev.type() == QEvent.Resize and self.isVisible():
            self._fit()
        return False

    def _fit(self):
        self.setGeometry(self.page.rect())
        x = self.panel.x() if self.panel.x() <= 0 else 0
        self.panel.setGeometry(x, 0, self.WIDTH, self.height())

    def open_drawer(self):
        if self.isVisible() and not self._closing:
            return
        self._closing = False
        if self.on_open:
            self.on_open()
        self.panel.setGeometry(-self.WIDTH, 0, self.WIDTH, self.page.height())
        self.setGeometry(self.page.rect())
        self.show()
        self.raise_()
        self.anim.stop()
        self.anim.setStartValue(QPoint(-self.WIDTH, 0))
        self.anim.setEndValue(QPoint(0, 0))
        self.anim.start()

    def close_drawer(self):
        if not self.isVisible() or self._closing:
            return
        self._closing = True
        self.anim.stop()
        self.anim.setStartValue(self.panel.pos())
        self.anim.setEndValue(QPoint(-self.WIDTH, 0))
        self.anim.start()

    def _anim_done(self):
        if self._closing:
            self._closing = False
            self.hide()

    def paintEvent(self, _):
        QPainter(self).fillRect(self.rect(), QColor(15, 23, 42, 110))      # dimmed page behind the drawer

    def mousePressEvent(self, ev):
        if not self.panel.geometry().contains(ev.pos()):
            self.close_drawer()


class MeterCheckPage(QWidget):
    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        c = card()
        cv = QVBoxLayout(c)
        cv.setContentsMargins(18, 14, 18, 16)
        cv.setSpacing(10)
        top = QHBoxLayout()
        h = QLabel("Meter check")
        h.setObjectName("h2")
        top.addWidget(h)
        top.addStretch()
        self.settings_btn = QPushButton("⚙  Meter settings")
        self.settings_btn.setToolTip("Set the DIP or the relay mode in the ready meters")
        top.addWidget(self.settings_btn)
        cv.addLayout(top)

        # status banner (colour = level: info / ok / warn / err, see show_status)
        self.status = QLabel("Checking meters…")
        self.status.setObjectName("status")
        self.status.setProperty("level", "info")
        self.status.setWordWrap(True)
        srow = QHBoxLayout()
        srow.addWidget(self.status, 1)
        self.issues = []
        self.issues_btn = QPushButton("")
        self.issues_btn.setToolTip("Show every COM port problem in a list")
        self.issues_btn.hide()
        self.issues_btn.clicked.connect(lambda: IssuesDialog(self, self.issues).exec_())
        srow.addWidget(self.issues_btn)
        cv.addLayout(srow)

        # summary tiles
        tiles = QHBoxLayout()
        self.tiles = {}
        for key, label in (("ready", "Meters ready"), ("skipped", "Skipped / failed"), ("dip", "Session DIP (min)")):
            self.tiles[key] = tile(label, "—")
            tiles.addWidget(self.tiles[key])
        cv.addLayout(tiles)

        # COM port selection: every port found on this PC is listed; tick the ones with a meter on them
        sel = QHBoxLayout()
        self.select_all = QCheckBox("Select all COM ports")
        self.select_all.setToolTip("Tick or untick every COM port in the list")
        self.sel_count = QLabel("")
        self.sel_count.setObjectName("muted")
        self.refresh_btn = QPushButton("Refresh COM ports")
        self.refresh_btn.setToolTip("Look for the COM ports connected to this PC again")
        sel.addWidget(self.select_all)
        sel.addWidget(self.sel_count)
        sel.addStretch()
        sel.addWidget(self.refresh_btn)
        cv.addLayout(sel)

        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(["COM (tick to use)", "PCBA serial", "Meter serial no.", "Relay mode", "Mode",
                                              "DIP (min)", "Connected"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.horizontalHeader().setMinimumHeight(32)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(34)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setFocusPolicy(Qt.NoFocus)
        cv.addWidget(self.table, 1)

        row = QHBoxLayout()
        self.all_btn = QPushButton("View all test points")
        row.addWidget(self.all_btn)
        row.addStretch()
        self.go = QPushButton("Go to test points →")
        self.go.setObjectName("primary")
        row.addWidget(self.go)
        cv.addLayout(row)
        v.addWidget(c)
        self._build_drawer()

    def _build_drawer(self):
        """Left off-canvas with the meter settings: DIP, relay mode and RTC, each in its own card."""
        self.drawer = SettingsDrawer(self)
        self.drawer.on_open = self._refresh_drawer_info
        b = self.drawer.body

        def hint(text):
            lbl = QLabel(text)
            lbl.setObjectName("muted")
            lbl.setWordWrap(True)
            return lbl

        def section(icon, title, cur_attr=None):
            """card with an icon + bold title (+ a 'current value' badge on the right); returns (card, layout)"""
            f = QFrame()
            f.setObjectName("setCard")
            lay = QVBoxLayout(f)
            lay.setContentsMargins(14, 12, 14, 14)
            lay.setSpacing(8)
            hd = QHBoxLayout()
            hd.setSpacing(10)
            ic = QLabel(icon)
            ic.setObjectName("setIcon")
            ic.setFixedSize(30, 30)
            ic.setAlignment(Qt.AlignCenter)
            tt = QLabel(title)
            tt.setObjectName("h3")
            hd.addWidget(ic)
            hd.addWidget(tt, 1)
            if cur_attr:
                cur = QLabel("")
                cur.setObjectName("curVal")
                cur.hide()
                setattr(self, cur_attr, cur)
                hd.addWidget(cur)
            lay.addLayout(hd)
            return f, lay

        # ---- header band
        hl = self.drawer.head_lay
        ic = QLabel("⚙")
        ic.setStyleSheet("font-size:17pt;")
        tv = QVBoxLayout()
        tv.setSpacing(1)
        t = QLabel("Meter settings")
        t.setStyleSheet("font-size:12pt; font-weight:bold;")
        sub = QLabel("Applied to the ready meters")
        sub.setObjectName("drawerSub")
        tv.addWidget(t)
        tv.addWidget(sub)
        close = QPushButton("✕")
        close.setObjectName("drawerClose")
        close.setToolTip("Close (Esc)")
        close.setCursor(Qt.PointingHandCursor)
        close.clicked.connect(self.drawer.close_drawer)
        hl.addWidget(ic)
        hl.addSpacing(6)
        hl.addLayout(tv, 1)
        hl.addWidget(close, 0, Qt.AlignTop)

        # ---- target strip: which meters the change hits
        self.target_strip = QLabel("")
        self.target_strip.setObjectName("targetStrip")
        b.addWidget(self.target_strip)

        BTN_W = 110                  # both buttons the same width -> they line up in one column

        # ---- DIP
        card_d, dl = section("⏱", "DIP", "cur_dip")
        row = QHBoxLayout()
        row.setSpacing(8)
        self.dip_input = QLineEdit()
        self.dip_input.setPlaceholderText("e.g. 30")
        self.dip_input.setValidator(QIntValidator(1, 60))
        self.dip_input.setMaxLength(2)
        self.dip_input.setAlignment(Qt.AlignCenter)
        self.dip_input.setToolTip("DIP in whole minutes: " + ", ".join(str(m) for m in ALLOWED_DIP_MINUTES))
        unit = QLabel("min")
        unit.setObjectName("muted")
        self.set_dip_btn = QPushButton("Set DIP")
        self.set_dip_btn.setObjectName("primary")
        self.set_dip_btn.setToolTip("Writes the DIP typed here into every ready meter and reads it back to confirm")
        row.addWidget(self.dip_input, 1)
        row.addWidget(unit)
        row.addWidget(self.set_dip_btn)
        dl.addLayout(row)
        dl.addWidget(hint("Allowed: " + ", ".join(str(m) for m in ALLOWED_DIP_MINUTES) + " minutes."))
        b.addWidget(card_d)

        # ---- relay mode
        card_r, rl = section("⏻", "Relay mode", "cur_relay")
        row2 = QHBoxLayout()
        row2.setSpacing(8)
        self.relay_input = QComboBox()
        for mode in RELAY_MODES:
            self.relay_input.addItem(f"Mode {mode}", mode)
        self.relay_input.setToolTip("Relay mode to write into the meters")
        self.set_relay_btn = QPushButton("Set mode")
        self.set_relay_btn.setObjectName("primary")
        self.set_relay_btn.setToolTip("Writes the chosen relay mode into every ready meter and reads it back to confirm")
        row2.addWidget(self.relay_input, 1)
        row2.addSpacing(unit.sizeHint().width() + 8)          # keeps the dropdown as wide as the DIP box above
        row2.addWidget(self.set_relay_btn)
        rl.addLayout(row2)
        b.addWidget(card_r)

        # ---- RTC
        card_c, cl = section("🕒", "Clock (RTC)")
        cl.addWidget(hint("Sets the meter date and time to the PC date and time."))
        self.set_rtc_btn = QPushButton("Set RTC now")
        self.set_rtc_btn.setToolTip("Sets the clock of every ready meter to this PC's current date and time")
        cl.addWidget(self.set_rtc_btn)
        b.addWidget(card_c)
        b.addStretch()

        # ---- footer
        fl = self.drawer.foot_lay
        fl.addWidget(hint("Esc to close"))
        fl.addStretch()
        close2 = QPushButton("Close")
        close2.clicked.connect(self.drawer.close_drawer)
        fl.addWidget(close2)

        for w in (self.dip_input, self.relay_input, self.set_dip_btn, self.set_relay_btn, self.set_rtc_btn):
            w.setFixedHeight(32)
        for w in (self.set_dip_btn, self.set_relay_btn):
            w.setFixedWidth(BTN_W)
        self.settings_btn.clicked.connect(self.drawer.open_drawer)

    def _refresh_drawer_info(self):
        """target strip + 'current' badges, taken from the summary tiles of the page (shown when the drawer opens)"""
        ready = self.tiles["ready"].val.text()
        dip = self.tiles["dip"].val.text()
        has_dip = dip not in ("", "—", "-")
        self.target_strip.setText(f"●  {ready} meter(s) ready" + (f"   ·   DIP {dip} min" if has_dip else ""))
        self.cur_dip.setVisible(has_dip)
        self.cur_dip.setText(f"current {dip}")
        self.cur_relay.hide()           # the relay mode differs per meter: it is shown in the table, not here

    def set_issues(self, issues):
        """issues of the last check: the banner stays one short line, the list opens with this button"""
        self.issues = list(issues)
        n = len(self.issues)
        self.issues_btn.setVisible(n > 0)
        self.issues_btn.setText(f"⚠  View {n} issue{'s' if n != 1 else ''}")

    def show_status(self, text, level="info"):
        """Status banner under the title. level: info (blue) / ok (green) / warn (amber) / err (red)."""
        self.status.setText(text)
        self.status.setProperty("level", level)
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)


class ChevronButton(QPushButton):
    """Square button with a chevron drawn in the exact centre (a text glyph like ‹ sits off-centre in its box)."""
    def __init__(self, direction="left"):
        super().__init__()
        self.direction = direction
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, e):
        super().paintEvent(e)                        # box (background / border / hover) from the stylesheet
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor("#0d47a1" if self.isEnabled() else "#a0aab6"), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        cx, cy, w, h = self.width() / 2.0, self.height() / 2.0, 3.5, 6.0
        s = -1 if self.direction == "left" else 1     # left chevron points to the left
        p.drawPolyline(QPointF(cx - s * w / 2, cy - h), QPointF(cx + s * w / 2, cy), QPointF(cx - s * w / 2, cy + h))
        p.end()


class RingTimer(QLabel):
    """MM:SS pill with a small progress ring on the left (fills as the test runs). Set .total (seconds) at start."""
    def __init__(self, text=""):
        super().__init__(text)
        self.total = 0
        self.rem = None

    def setText(self, t):
        super().setText(t)
        try:
            m, sec = t.split(":")
            self.rem = int(m) * 60 + int(sec)
        except ValueError:
            self.rem = None
        self.update()

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        d = 22
        r = QRectF(14, (self.height() - d) / 2, d, d)
        p.setPen(QPen(QColor("#bbdefb"), 3))
        p.drawEllipse(r)
        if self.total and self.rem is not None:
            frac = min(1.0, max(0.0, 1 - self.rem / self.total))
            p.setPen(QPen(QColor("#1976d2"), 3, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(r, 90 * 16, int(-frac * 360 * 16))
        p.end()


TP_ROLE = Qt.UserRole + 1          # dict(idx, name, sub, status) painted by TPDelegate
TP_COLORS = {                       # status -> (accent, pill background, pill text)
    "Done": ("#2e7d32", "#dff3e1", "#1b5e20"),
    "Running": ("#1976d2", "#dbeafe", "#0d47a1"),
    "Stopped": ("#ef6c00", "#ffe9d2", "#b34700"),
    "Pending": ("#b0bac6", "#eceff3", "#5b6877"),
}


class TPDelegate(QStyledItemDelegate):
    """Paints each test point as a card: accent bar, number badge, name, details and a status pill."""
    H = 68

    def sizeHint(self, option, index):
        return QSize(option.rect.width(), self.H)

    def paint(self, p, option, index):
        d = index.data(TP_ROLE) or {"idx": index.row(), "name": index.data(Qt.DisplayRole) or "",
                                    "sub": "", "status": "Pending"}
        accent, pill_bg, pill_fg = TP_COLORS.get(d["status"], TP_COLORS["Pending"])
        sel = bool(option.state & QStyle.State_Selected)
        hov = bool(option.state & QStyle.State_MouseOver)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = option.rect.adjusted(4, 3, -4, -3)
        path = QPainterPath()
        path.addRoundedRect(QRectF(r), 8, 8)
        p.fillPath(path, QColor("#e8f1fd" if sel else ("#f5f8fc" if hov else "#ffffff")))
        p.setPen(QPen(QColor("#1976d2" if sel else "#dde3ec"), 1.5 if sel else 1))
        p.drawPath(path)
        p.setClipPath(path)                               # accent bar on the left edge
        p.fillRect(QRect(r.left(), r.top(), 5, r.height()), QColor(accent))
        p.setClipping(False)
        # number badge
        b = QRect(r.left() + 14, r.center().y() - 14, 28, 28)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(accent))
        p.drawEllipse(b)
        p.setPen(QColor("#ffffff"))
        bf = QFont(option.font)
        bf.setBold(True)
        p.setFont(bf)
        p.drawText(b, Qt.AlignCenter, "✓" if d["status"] == "Done" else str(d["idx"] + 1))
        # status pill (right, top)
        pf = QFont(option.font)
        pf.setPointSizeF(7.5)
        pf.setBold(True)
        p.setFont(pf)
        pw = p.fontMetrics().horizontalAdvance(d["status"]) + 16
        pill = QRect(r.right() - pw - 8, r.top() + 9, pw, 18)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(pill_bg))
        p.drawRoundedRect(pill, 9, 9)
        p.setPen(QColor(pill_fg))
        p.drawText(pill, Qt.AlignCenter, d["status"])
        # name + details
        tx = b.right() + 10
        name_r = QRect(tx, r.top() + 8, pill.left() - tx - 6, 20)
        p.setPen(QColor("#0d47a1" if sel else "#1a2332"))
        p.setFont(bf)
        p.drawText(name_r, Qt.AlignVCenter | Qt.AlignLeft,
                   p.fontMetrics().elidedText(d["name"], Qt.ElideRight, name_r.width()))
        sub_r = QRect(tx, r.top() + 31, r.right() - tx - 8, r.height() - 36)
        sf = QFont(option.font)
        sf.setPointSizeF(8)
        p.setFont(sf)
        p.setPen(QColor("#6b7888"))
        p.drawText(sub_r, Qt.AlignTop | Qt.AlignLeft,
                   p.fontMetrics().elidedText(d["sub"], Qt.ElideRight, sub_r.width()))
        p.restore()


class TestPage(QWidget):
    DRAWER_W = 340

    def __init__(self):
        super().__init__()
        self.setObjectName("testpage")            # scopes the execution-page styles in QSS
        h = QHBoxLayout(self)
        h.setSpacing(0)                           # drawer and main area touch, one divider line between
        # ---- left: off-canvas drawer with the test points (slides in / out)
        self.drawer = card()
        self.drawer.setFixedWidth(self.DRAWER_W)
        self.drawer.setStyleSheet("QFrame#card { border-top-right-radius:0; border-bottom-right-radius:0; border-right:none; }")
        lv = QVBoxLayout(self.drawer)
        head = QHBoxLayout()
        t = QLabel("Test points")
        t.setObjectName("h2")
        head.addWidget(t, 1)
        self.close_btn = ChevronButton("left")
        self.close_btn.setToolTip("Hide test points")
        self.close_btn.setFixedSize(30, 30)
        self.close_btn.setStyleSheet("QPushButton{padding:0;}")
        self.close_btn.clicked.connect(lambda: self.set_drawer(False))
        head.addWidget(self.close_btn)
        lv.addLayout(head)
        prow = QHBoxLayout()
        self.progress = QLabel("")
        self.progress.setObjectName("muted")
        self.pct = QLabel("0%")
        self.pct.setStyleSheet("font-weight:bold; color:#2e7d32;")
        prow.addWidget(self.progress, 1)
        prow.addWidget(self.pct)
        lv.addLayout(prow)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        self.bar.setStyleSheet("QProgressBar{background:#e3e9f1;border:none;border-radius:3px;}"
                               "QProgressBar::chunk{background:#2e7d32;border-radius:3px;}")
        lv.addWidget(self.bar)
        frow = QHBoxLayout()
        frow.setSpacing(6)
        self.flt = QButtonGroup(self)
        for i, name in enumerate(["All", "Pending", "Done"]):
            fb = QPushButton(name)
            fb.setCheckable(True)
            fb.setProperty("flt", "1")
            self.flt.addButton(fb, i)
            frow.addWidget(fb)
        self.flt.button(0).setChecked(True)
        frow.addStretch()
        lv.addLayout(frow)
        self.list = QListWidget()
        self.list.setItemDelegate(TPDelegate(self.list))
        self.list.setMouseTracking(True)
        self.list.setSpacing(1)
        self.list.setStyleSheet("QListWidget{background:transparent;border:none;}")
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.ElideRight)
        lv.addWidget(self.list)
        self.all_btn = QPushButton("View all test points")
        lv.addWidget(self.all_btn)
        h.addWidget(self.drawer)
        self._drawer_open = True
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(220)
        self._anim.valueChanged.connect(lambda w: self.drawer.setFixedWidth(int(w)))
        self._anim.finished.connect(self._drawer_done)

        right = card()
        self.right = right
        rv = QVBoxLayout(right)
        top = QHBoxLayout()
        # plain hamburger (no box) + a thin separator line, left of the title; shown only while the drawer is hidden
        self.open_wrap = QWidget()
        ow = QHBoxLayout(self.open_wrap)
        ow.setContentsMargins(0, 0, 0, 0)
        ow.setSpacing(12)
        self.open_btn = QPushButton("☰")
        self.open_btn.setToolTip("Show test points")
        self.open_btn.setCursor(Qt.PointingHandCursor)
        self.open_btn.setFixedSize(36, 36)
        self.open_btn.setStyleSheet("QPushButton{background:#eaf1fb; border:none; border-radius:8px; padding:0; "
                                    "font-size:16pt; color:#0d47a1;} QPushButton:hover{background:#d6e4f7;}")
        self.open_btn.clicked.connect(lambda: self.set_drawer(True))
        sep = QFrame()
        sep.setFixedWidth(1)
        sep.setStyleSheet("QFrame{background:#d5dde8; border:none;}")
        ow.addWidget(self.open_btn, 0, Qt.AlignVCenter)
        ow.addWidget(sep)
        self.open_wrap.hide()
        top.addWidget(self.open_wrap)
        top.addSpacing(4)
        tv = QVBoxLayout()
        tv.setSpacing(3)
        self.eyebrow = QLabel("")
        self.eyebrow.setObjectName("eyebrow")
        self.title = QLabel("")
        self.title.setObjectName("h2")
        self.title.setWordWrap(True)
        chips = QHBoxLayout()                     # status / MD reset / channel chips
        chips.setSpacing(8)
        self.st_chip = QLabel("")
        self.st_chip.setObjectName("chipSt")
        self.md_reset_lbl = QLabel("")
        self.md_reset_lbl.setObjectName("chip")
        self.ch_chip = QLabel("")
        self.ch_chip.setObjectName("chip")
        for c in (self.st_chip, self.md_reset_lbl, self.ch_chip):
            chips.addWidget(c)
        chips.addStretch()
        self.sub = QLabel("")
        self.sub.setObjectName("muted")
        tv.addWidget(self.eyebrow)
        tv.addWidget(self.title)
        tv.addLayout(chips)
        tv.addWidget(self.sub)
        top.addLayout(tv, 1)
        tmv = QVBoxLayout()
        tmv.setSpacing(1)
        self.timer = RingTimer("--:--")
        self.timer.setObjectName("timer")
        self.timer_cap = QLabel("remaining")
        self.timer_cap.setObjectName("muted")
        self.timer_cap.setAlignment(Qt.AlignCenter)
        tmv.addWidget(self.timer)
        tmv.addWidget(self.timer_cap)
        top.addLayout(tmv)
        rv.addLayout(top)
        hl = QFrame()                             # thin divider under the header block
        hl.setFixedHeight(1)
        hl.setStyleSheet("QFrame{background:#e3e8ef; border:none;}")
        rv.addWidget(hl)

        tiles = QHBoxLayout()
        tiles.setSpacing(12)
        self.tiles = {}
        for k in DOSAGE_KEYS:
            self.tiles[k] = tile(DOSAGE_LABELS[k], margins=(14, 10, 14, 10))
            self.tiles[k].setProperty("accent", k)
            self._shadow(self.tiles[k])
            tiles.addWidget(self.tiles[k])
        self.tiles["limit"] = tile("Limit ±%", margins=(14, 10, 14, 10))
        self.tiles["limit"].setProperty("accent", "limit")
        self._shadow(self.tiles["limit"])
        tiles.addWidget(self.tiles["limit"])
        rv.addLayout(tiles)

        segrow = QHBoxLayout()
        segrow.setSpacing(4)
        self.blocks = QButtonGroup(self)
        for i, name in enumerate(["Initial", "Final", "Difference", "% Error"]):
            b = QPushButton(name)
            b.setCheckable(True)
            b.setProperty("seg", "1")
            self.blocks.addButton(b, i)
            segrow.addWidget(b)
        self.blocks.button(0).setChecked(True)
        segrow.addStretch()
        rv.addLayout(segrow)

        self.table = QTableWidget(0, 3 + len(REGISTERS))
        # two-line headers ("MD kVA" / "Imp") so that long names are not cut off
        two_line = [chr(10).join(r[1].rsplit(" ", 1)) for r in REGISTERS]
        self.table.setHorizontalHeaderLabels(["COM port", "Mode"] + two_line + ["Status"])
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(36)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setFocusPolicy(Qt.NoFocus)
        hdr = self.table.horizontalHeader()
        hdr.setMinimumHeight(42)
        hdr.setSectionResizeMode(QHeaderView.Stretch)        # other columns share the free space
        hdr.setMinimumSectionSize(70)                        # never narrower than this
        last = self.table.columnCount() - 1                  # Status column
        hdr.setSectionResizeMode(last, QHeaderView.Fixed)
        self.table.setColumnWidth(last, 120)                 # Status width in pixels
        rv.addWidget(self.table, 1)

        bottom = QHBoxLayout()
        self.final_now = QPushButton("Take final read now")
        self.to_report = QPushButton("View report →")
        self.to_report.setObjectName("primary")
        self.to_report.setMinimumWidth(140)
        bottom.addWidget(self.final_now)
        bottom.addStretch()
        bottom.addWidget(self.to_report)
        rv.addLayout(bottom)
        h.addWidget(right, 1)
        self._square_main(True)

    @staticmethod
    def _shadow(w):
        """soft drop shadow so the stat boxes lift off the card"""
        fx = QGraphicsDropShadowEffect(w)
        fx.setBlurRadius(14)
        fx.setOffset(0, 2)
        fx.setColor(QColor(13, 71, 161, 40))
        w.setGraphicsEffect(fx)

    def set_drawer(self, show):
        """Slides the test point drawer in / out; the ☰ button on the right shows while it is hidden."""
        if show == self._drawer_open:
            return
        self._drawer_open = show
        self._anim.stop()
        self._square_main(show)
        if show:
            self.drawer.show()
            self.open_wrap.hide()
        self._anim.setStartValue(self.drawer.width())
        self._anim.setEndValue(self.DRAWER_W if show else 0)
        self._anim.start()

    def _square_main(self, attached):
        """main card: square left corners while the drawer touches it, fully rounded when the drawer is hidden"""
        self.right.setStyleSheet("QFrame#card { border-top-left-radius:0; border-bottom-left-radius:0; }"
                                 if attached else "")

    def _drawer_done(self):
        if not self._drawer_open:
            self.drawer.hide()                 # also removes the layout gap
            self.open_wrap.show()


class ReportPage(QWidget):
    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        self.tabs = QTabWidget()
        self.tabs.setTabPosition(QTabWidget.South)
        v.addWidget(self.tabs, 1)
        row = QHBoxLayout()
        self.back = QPushButton("← Test points")
        self.batch = QPushButton("New batch")
        self.batch.setToolTip("Next set of meters on the same bench")
        self.new = QPushButton("New session")
        self.export = QPushButton("Export Excel")
        self.export.setObjectName("primary")
        row.addWidget(self.back)
        row.addStretch()
        row.addWidget(self.batch)
        row.addWidget(self.new)
        row.addWidget(self.export)
        v.addLayout(row)


class AllTestsPage(QWidget):
    """Overview of every test point (table) + side panel to add a new one."""
    COLS = ["#", "Test point", "Channel", "Mode", "Voltage", "Current", "PF", "Test min",
            "kWh", "kVAh", "kVArh", "MD kW", "MD kVA", "MD reset", "Checked (Forward)", "Checked (Net)"]
    IMP = ["kwh_imp", "kvah_imp", "md_kw_imp", "md_kva_imp"]
    EXP = ["kwh_exp", "kvah_exp", "md_kw_exp", "md_kva_exp"]

    def __init__(self):
        super().__init__()
        self.dip = None          # session DIP (minutes) read from the meters; MainWindow keeps it current
        h = QHBoxLayout(self)

        # ---- left: table of all test points
        c = card()
        cv = QVBoxLayout(c)
        t = QLabel("All test points")
        t.setObjectName("h2")
        cv.addWidget(t)
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        cv.addWidget(self.table, 1)
        row = QHBoxLayout()
        self.back = QPushButton("← Back")
        row.addWidget(self.back)
        row.addStretch()
        self.edit = QPushButton("Edit selected test point")
        row.addWidget(self.edit)
        self.remove = QPushButton("Remove selected test point")
        row.addWidget(self.remove)
        cv.addLayout(row)
        h.addWidget(c, 1)

        # ---- right: add-new-test-point side panel
        side = card()
        side.setFixedWidth(330)
        sv = QVBoxLayout(side)
        self.editing = None                      # index of the test point being edited, None = adding
        self.side_title = QLabel("Add new test point")
        self.side_title.setObjectName("h2")
        sv.addWidget(self.side_title)
        g = QGridLayout()
        self.channel = QComboBox()
        self.channel.addItems(["Phase", "Neutral"])
        self.direction = QComboBox()
        self.direction.addItems(["Import", "Export"])
        self.voltage = QDoubleSpinBox()
        self.voltage.setRange(0.1, 1000)
        self.voltage.setValue(240)
        self.voltage.setSuffix(" V")
        self.current = QDoubleSpinBox()
        self.current.setRange(0.01, 1000)
        self.current.setDecimals(2)
        self.current.setValue(10)
        self.current.setSuffix(" A")
        self.pf = QDoubleSpinBox()
        self.pf.setRange(0.01, 1.0)
        self.pf.setDecimals(3)
        self.pf.setSingleStep(0.1)
        self.pf.setValue(1.0)
        self.pf_type = QComboBox()
        self.pf_type.addItems(["Lag", "Lead", "Lag + Lead"])
        self.minutes = QDoubleSpinBox()
        self.minutes.setRange(0.1, 600)
        self.minutes.setDecimals(1)
        self.minutes.setValue(10)
        self.minutes.setSuffix(" min")
        for r, (lbl, w) in enumerate([("Channel", self.channel), ("Mode", self.direction),
                                      ("Voltage", self.voltage), ("Current", self.current),
                                      ("PF", self.pf), ("PF type", self.pf_type),
                                      ("Test time", self.minutes)]):
            g.addWidget(QLabel(lbl), r, 0)
            g.addWidget(w, r, 1)
        sv.addLayout(g)
        self.md_reset = QCheckBox("MD reset before the test")
        self.md_reset.setToolTip("When ticked, Start test first resets the MD of every meter, then takes the initial reading.")
        sv.addWidget(self.md_reset)

        self.preview = QLabel("")
        self.preview.setObjectName("muted")
        self.preview.setWordWrap(True)
        sv.addWidget(self.preview)
        self.add = QPushButton("Add test point")
        self.add.setObjectName("primary")
        sv.addWidget(self.add)
        self.cancel = QPushButton("Cancel edit")
        self.cancel.setVisible(False)
        sv.addWidget(self.cancel)
        sv.addStretch()
        h.addWidget(side)

        for w in (self.channel, self.direction, self.pf_type):
            w.currentIndexChanged.connect(self._autofill)
        for w in (self.voltage, self.current, self.pf, self.minutes):
            w.valueChanged.connect(self._update_preview)
        self._autofill()

    def check_lists(self):
        """Registers checked for each meter mode - fixed rule, nothing to enter:
        Forward meter: import registers + Q1 (lag) / Q4 (lead)
        Net meter:     import registers (Import mode) or export registers (Export mode)
                       + Q1/Q4 (import lag/lead) or Q3/Q2 (export lag/lead)."""
        lag = self.pf_type.currentText() == "Lag"
        export = self.direction.currentText() == "Export"
        imp = self.IMP + ["kvarh_q1" if lag else "kvarh_q4"]
        exp = self.EXP + ["kvarh_q3" if lag else "kvarh_q2"]
        return {"Forward": imp, "Net": exp if export else imp}

    def _autofill(self, *_):
        self._update_preview()

    def _tp_fields(self):
        v, i, pf, t = (self.voltage.value(), self.current.value(), self.pf.value(), self.minutes.value())
        lead = self.pf_type.currentText() in ("Lead", "Lag + Lead")   # Lag+Lead: kVArh quadrant of the lead side
        return v, i, pf, t, lead

    def _pf_text(self):
        """PF type as stored in the test point text: Lag / Lead / Lag+Lead."""
        return self.pf_type.currentText().replace(" ", "")

    def _update_preview(self, *_):
        v, i, pf, t, lead = self._tp_fields()
        tp = {"voltage": f"{v:g} V", "current": f"{i:g} A",
              "pf": f"{pf:g} {self._pf_text()}", "test_minutes": t}
        d = compute_dosage(tp, self.dip)
        short = {r[0]: r[1] for r in REGISTERS}
        cl = self.check_lists()
        dip_note = (f"MD uses the meter DIP: {self.dip:g} min" if self.dip else
                    "DIP not read from a meter yet - MD is NA (run the COM port check first)")
        self.preview.setText(
            "Calculated dosage:  " + "   ".join(f"{DOSAGE_LABELS[k]} {fmt4(d[k])}" for k in DOSAGE_KEYS)
            + f"\n{dip_note}"
            + "\n\nChecked (Forward): " + ", ".join(short[k] for k in cl["Forward"])
            + "\nChecked (Net): " + ", ".join(short[k] for k in cl["Net"]))

    def start_edit(self, idx, tp):
        """Loads an existing test point into the side panel form."""
        def num(text):
            m = re.search(r"\d+(?:\.\d+)?", str(text))
            return float(m.group()) if m else 0.0
        widgets = (self.channel, self.direction, self.pf_type, self.voltage, self.current, self.pf, self.minutes)
        for w in widgets:
            w.blockSignals(True)
        self.channel.setCurrentText("Phase" if tp.get("channel") == "A" else "Neutral")
        self.direction.setCurrentText(tp.get("direction", "Import"))
        pft = str(tp.get("pf", "")).lower().replace(" ", "")
        self.pf_type.setCurrentText("Lag + Lead" if "lag+lead" in pft else "Lead" if "lead" in pft else "Lag")
        self.voltage.setValue(num(tp.get("voltage")))
        self.current.setValue(num(tp.get("current")))
        self.pf.setValue(num(tp.get("pf")))
        self.minutes.setValue(num(tp.get("test_minutes")))
        self.md_reset.setChecked(bool(tp.get("md_reset", False)))
        for w in widgets:
            w.blockSignals(False)
        self.editing = idx
        self.side_title.setText(f"Edit test point #{idx + 1}")
        self.add.setText("Save changes")
        self.cancel.setVisible(True)
        self._update_preview()

    def end_edit(self):
        self.editing = None
        self.side_title.setText("Add new test point")
        self.add.setText("Add test point")
        self.cancel.setVisible(False)

    def build_tp(self):
        """Returns the new test point dict (without dosage) from the form."""
        v, i, pf, t, lead = self._tp_fields()
        chan = self.channel.currentText()
        export = self.direction.currentText() == "Export"
        tp = {"voltage": f"{v:g} V", "current": f"{i:g} A",
              "pf": f"{pf:g} {self._pf_text()}",
              "test_minutes": int(t) if float(t).is_integer() else t}
        kwh = compute_dosage(tp)["kwh"]
        tp = {
            "name": f"{'A' if chan == 'Phase' else 'N'} {'Reverse' if export else 'Forward'} {kwh:g} {pf:g}{'L+C' if self._pf_text() == 'Lag+Lead' else 'C' if lead else 'L'}",
            "header": f"Dial in {chan} Channel, {self.direction.currentText()} Mode, {v:g}V, {i:g}A, "
                      f"{pf:g} {self._pf_text()} for {t:g} Minute",
            "channel": "A" if chan == "Phase" else "N",
            "direction": self.direction.currentText(),
            **tp,
            "check": self.check_lists(),
            "md_reset": self.md_reset.isChecked(),
        }
        return tp


# ======================================================================= main
class MainWindow(QMainWindow):
    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg
        self.io = make_io(cfg)
        self.session = None
        self.job = None
        self.job_tag = 0
        self._old_jobs = []
        self.ports_checked = False
        self.state = "idle"     # idle / initial / bench / running / final
        self.cur = 0             # current test point index
        self.t_end = None
        self._all_from = 1       # page to return to from "all test points"
        self.setWindowTitle(f"Polaris · Dial Test · V{APP_VERSION}")
        self.resize(1280, 760)

        root = QWidget()
        rv = QVBoxLayout(root)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.setSpacing(0)

        hdr = QFrame()
        hdr.setObjectName("hdr")
        hdr.setFixedHeight(52)
        hl = QHBoxLayout(hdr)
        hl.setContentsMargins(16, 0, 16, 0)
        t = QLabel("Dial Test")
        t.setObjectName("title")
        self.lbl_session = QLabel("")
        self.lbl_session.setObjectName("session")
        logo = self._logo_label()
        mid = Qt.AlignVCenter                   # everything on the left of the header is centred vertically
        if logo is not None:                    # assets/logo.png, shown before the name
            hl.addWidget(logo, 0, mid)
            hl.addSpacing(14)
            div = QFrame()                      # thin divider between the logo and the name
            div.setObjectName("hdrDivider")
            div.setFixedSize(1, 28)
            hl.addWidget(div, 0, mid)
            hl.addSpacing(14)
        f = t.font()                            # "Dial Test" shown as DIAL TEST with a little letter spacing
        f.setCapitalization(QFont.AllUppercase)
        f.setLetterSpacing(QFont.AbsoluteSpacing, 1.6)
        t.setFont(f)
        t.setAlignment(Qt.AlignVCenter | Qt.AlignLeft)
        hl.addWidget(t, 0, mid)
        hl.addSpacing(8)
        ver = QLabel(f"V{APP_VERSION}")
        ver.setObjectName("session")            # same pill look as the session label
        ver.setToolTip("Tool version")
        hl.addWidget(ver, 0, mid)
        hl.addSpacing(14)
        self.lbl_session.hide()                 # session pill (bench / type / operator), shown once a bench is open
        hl.addWidget(self.lbl_session, 0, mid)
        hl.addStretch()
        self.chips = []
        for i, name in enumerate(["1 Meter check", "2 Test points", "3 Report"]):
            c = QLabel(name)
            c.setProperty("chip", "1")
            self.chips.append(c)
            hl.addWidget(c)
        hl.addSpacing(16)
        self.btn_start = QPushButton("▶  Start Test")
        self.btn_start.setObjectName("start")
        self.btn_stop = QPushButton("■  Stop Test")
        self.btn_stop.setObjectName("stop")
        self.btn_check = QPushButton("Check COM ports")
        self.btn_check.setObjectName("primary")
        self.btn_check.setEnabled(False)
        self.btn_comcheck = QPushButton("← COM port check")
        self.btn_batch = QPushButton("New batch")
        self.btn_batch.setToolTip("Next set of meters on the same bench: clears the results and checks the COM ports again")
        hl.addWidget(self.btn_comcheck)
        hl.addWidget(self.btn_check)
        hl.addWidget(self.btn_batch)
        hl.addWidget(self.btn_start)
        hl.addWidget(self.btn_stop)
        rv.addWidget(hdr)

        self.stack = QStackedWidget()
        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(14, 14, 14, 14)
        bl.addWidget(self.stack)
        rv.addWidget(body, 1)
        self.setCentralWidget(root)

        self.p_meter, self.p_test, self.p_report = MeterCheckPage(), TestPage(), ReportPage()
        self.p_all = AllTestsPage()
        for p in (self.p_meter, self.p_test, self.p_report, self.p_all):   # p_all = index 3
            self.stack.addWidget(p)

        self.tick = QTimer(self)
        self.tick.timeout.connect(self._tick)

        self.btn_check.clicked.connect(self.check_ports)
        self.btn_comcheck.clicked.connect(lambda: self.show_page(0))
        self.btn_batch.clicked.connect(self.new_batch)
        self.p_meter.select_all.clicked.connect(self.select_all_ports)
        self.p_meter.refresh_btn.clicked.connect(self.refresh_ports)
        self.p_meter.table.itemChanged.connect(self.on_port_toggled)
        self.p_meter.set_relay_btn.clicked.connect(self.set_relay_mode)
        self.p_meter.set_rtc_btn.clicked.connect(self.set_rtc)
        self.p_meter.set_dip_btn.clicked.connect(self.set_dip)
        self.p_meter.dip_input.returnPressed.connect(self.set_dip)
        self.p_report.batch.clicked.connect(self.new_batch)
        self.btn_start.clicked.connect(self.start_test)
        self.btn_stop.clicked.connect(self.stop_test)
        self.update_buttons()
        self.p_meter.go.clicked.connect(self.goto_tests)
        self.p_test.list.currentRowChanged.connect(self._select_tp)
        self.p_test.flt.buttonClicked.connect(lambda _b: self.apply_tp_filter())
        self.p_test.blocks.buttonClicked.connect(lambda *_: self.render_test_table())
        self.p_test.final_now.clicked.connect(self.final_now)
        self.p_test.to_report.clicked.connect(self.goto_report)
        self.p_test.all_btn.clicked.connect(self.goto_all)
        self.p_meter.all_btn.clicked.connect(self.goto_all)
        self.p_all.add.clicked.connect(self.add_test_point)
        self.p_all.remove.clicked.connect(self.remove_test_point)
        self.p_all.edit.clicked.connect(self.edit_test_point)
        self.p_all.cancel.clicked.connect(self.p_all.end_edit)
        self.p_all.back.clicked.connect(lambda: self.show_page(self._all_from))
        self.p_report.back.clicked.connect(self.goto_tests)
        self.p_report.new.clicked.connect(self.new_session)
        self.p_report.export.clicked.connect(self.export)

    @staticmethod
    def _logo_label():
        """The logo of the header: assets/logo.png next to the tool (None if the file is missing)."""
        path = asset_path("logo.png")
        pm = QPixmap(path)
        if pm.isNull():
            logging.warning(f"logo not found or not an image: {path}")
            return None
        lbl = QLabel()
        lbl.setPixmap(pm.scaledToHeight(30, Qt.SmoothTransformation))
        lbl.setToolTip("Polaris")
        return lbl

    # ------------------------------------------------------------ session
    def open_bench(self):
        self.p_all.end_edit()
        dlg = OpenBenchDialog(self.cfg, self.session)
        if dlg.exec_() != QDialog.Accepted:
            return False
        op, bench, btype = dlg.values()
        tps = load_json(self.cfg["test_points"][btype])
        # dosage is calculated from voltage/current/pf/test_minutes. The MD values also need the meter DIP,
        # which is only known after the COM port check -> NA until then (update_session_dip stores them).
        for tp in tps:
            tp["dosage"] = compute_dosage(tp)
        if not tps:
            QMessageBox.warning(self, "No test points",
                                f"No {btype} test points configured in {self.cfg['test_points'][btype]}.")
            return self.open_bench()
        self.session = Session(op, bench, btype, tps, self.cfg.get("limits_percent", {"default": 1.0}),
                               meters=self._detect_meters())
        self._show_meter_check(self._ports_status("Tick the COM ports with a meter, then press 'Check COM ports'"))
        return True

    def _detect_meters(self, old=()):
        """One Meter per COM port found on this PC. Ports seen before keep their tick (old = earlier meters)."""
        ticked = {m.port: m.selected for m in old}
        ports = detect_com_ports(self.cfg.get("com_ports", []))
        logging.info(f"COM ports found on this PC: {ports}")
        return [Meter(p, selected=ticked.get(p, True)) for p in ports]

    def _ports_status(self, text):
        n = len(self.session.meters)
        return text if n else "No COM port found on this PC. Connect the meters and press 'Refresh COM ports'"

    def _port_selection_locked(self):
        s = self.session
        return (not s or self.state != "idle" or not self._job_idle()
                or any(r.status == "Done" for r in s.results.values()))

    def select_all_ports(self):
        """'Select all' box: ticks every COM port, or unticks them all when they were all ticked."""
        s = self.session
        if not s or self._port_selection_locked():
            self.render_meters()
            return
        on = not all(m.selected for m in s.meters)
        for m in s.meters:
            self._set_selected(m, on)
        self.after_selection_change()

    @staticmethod
    def _set_selected(m, on):
        """A port whose tick changes loses its old check result: a ticked port must be checked again."""
        if m.selected != on:
            m.selected = on
            m.reset()

    def on_port_toggled(self, it):
        if self._rendering or it.column() != 0 or not self.session:
            return
        r = it.row()
        if r >= len(self.session.meters):
            return
        if self._port_selection_locked():
            self.render_meters()               # not now: put the tick back
            return
        self._set_selected(self.session.meters[r], it.checkState() == Qt.Checked)
        self.after_selection_change()

    def after_selection_change(self):
        s = self.session
        self.update_session_dip()
        self.render_meters()
        self.update_buttons()
        if self.ports_checked:
            n = sum(m.selected for m in s.meters)
            self.p_meter.show_status(f"{n} COM port(s) selected · {len(s.test_meters())} ready · "
                                     "press 'Check COM ports' for ports not checked yet", "info")

    def refresh_ports(self):
        """Looks for the COM ports connected to the PC again; keeps the state of the ports still there."""
        s = self.session
        if not s or self._port_selection_locked():
            if s:
                QMessageBox.information(self, "Refresh COM ports", "Not possible now: a test or a meter reading is "
                                        "running, or test points are already done.\n\nPress New batch first.")
            return
        found = {m.port: m for m in self._detect_meters(s.meters)}
        old = {m.port: m for m in s.meters}
        s.meters = [old.get(p, found[p]) for p in found]
        self.p_meter.table.setRowCount(len(s.meters))
        self.update_session_dip()
        self.render_meters()
        self.update_buttons()
        new = [p for p in found if p not in old]
        self.p_meter.show_status(self._ports_status(
            f"{len(s.meters)} COM port(s) found" + (f" · new: {', '.join(new)}" if new else "")
            + " · tick the ones with a meter, then press 'Check COM ports'"), "info")

    def _show_meter_check(self, status):
        """Meter check page of a fresh session / batch: no meter checked, no DIP, no results."""
        s = self.session
        self.lbl_session.setText(f"{s.bench} · {s.bench_type} · {s.operator}")
        self.lbl_session.show()
        self.cur = 0
        self.state = "idle"
        self.p_test.list.clear()          # rebuilt by "Go to test points"
        self.show_page(0)
        self.ports_checked = False
        self.p_meter.table.setRowCount(len(s.meters))
        for m in s.meters:
            m.reset()
        self._dip_from = None
        self.p_all.dip = None
        self.render_meters()
        self.p_meter.show_status(status, "info")
        self.p_meter.set_issues([])

    def new_batch(self):
        """Next batch of meters on the same bench: same operator, bench and test points. The results and the meters
        are cleared; the COM ports are checked again and the DIP is read again from the new meters."""
        s = self.session
        if not s or self.state != "idle" or not self._job_idle():
            return
        if any(r.status == "Done" for r in s.results.values()) and not ask(
                self, "New batch",
                "Start a new batch with new meters?\n\nThe results of the current batch are cleared. "
                "Export the Excel report first if you still need it."):
            return
        self.p_all.end_edit()
        self.io.close_all()
        for tp in s.test_points:
            tp["dosage"] = compute_dosage(tp)        # no DIP until the new meters are checked
        logging.info(f"new batch: {s.bench} {s.bench_type} {s.operator}, {len(s.test_points)} test points, "
                     f"{len(s.meters)} COM ports")
        self.session = Session(s.operator, s.bench, s.bench_type, s.test_points, s.limits,
                               meters=self._detect_meters(s.meters))
        self._show_meter_check(self._ports_status(
            "New batch · put the next meters on the bench, tick their COM ports, then press 'Check COM ports'"))

    def check_ports(self):
        """Checks the ticked COM ports only."""
        if self.session and self._job_idle():
            chosen = [m for m in self.session.meters if m.selected]
            if not chosen:
                self.p_meter.show_status("No COM port ticked - tick the ports with a meter first "
                                         "(or press 'Refresh COM ports')", "err")
                return
            self.ports_checked = True
            self.run_meter_check(chosen)

    def set_dip(self):
        """Writes the DIP chosen on the Meter check page into every ready meter, reads it back to confirm and
        then uses it as the session DIP (reference MD values, test execution, report)."""
        s = self.session
        if not s or self.state != "idle" or not self._job_idle():
            return
        text = self.p_meter.dip_input.text().strip()
        ready = s.ready_meters()
        if not text:
            QMessageBox.information(self, "Set DIP", "Enter the new DIP in minutes first.")
            return
        minutes = int(text) if text.isdigit() else None
        if minutes not in ALLOWED_DIP_MINUTES:
            QMessageBox.warning(self, "Set DIP", f"'{text}' is not a valid DIP.\n\nEnter whole minutes that divide 60: "
                                + ", ".join(str(m) for m in ALLOWED_DIP_MINUTES) + ".")
            return
        if not ready:
            QMessageBox.information(self, "Set DIP", "No meter is ready. Press 'Check COM ports' first.")
            return
        if any(r.status == "Done" for r in s.results.values()):
            QMessageBox.warning(self, "Set DIP", "Test points are already done with the current DIP. A different DIP "
                                "would change those results.\n\nPress New batch first, then set the DIP.")
            return
        if not ask(self, "Set DIP in meters",
                   f"Write DIP {minutes} min into {len(ready)} meter(s) ({', '.join(m.port for m in ready)})?\n\n"
                   "This changes the configuration of the meters."):
            return
        self.p_meter.drawer.close_drawer()        # the result is shown in the status banner and the table
        io, mt = self.io, s.bench_type
        results = {}
        logging.info(f"set DIP {minutes} min in {[m.port for m in ready]}")
        self.p_meter.show_status(f"Setting DIP {minutes} min in {len(ready)} meter(s)…", "info")

        def work(m, emit):
            emit("dipset", m, io.set_dip(m.port, minutes, mt))

        def on_msg(msg):
            kind, m, val = msg
            if kind == "error":
                results[m.port] = (False, None, val)
            else:
                results[m.port] = val
                if val[1]:                       # the DIP the meter reads back now
                    m.dip, m.dip_read = val[1], True
            self.render_meters()

        def done():
            failed = [f"{m.port}: {results.get(m.port, (False, None, 'no answer'))[2]}"
                      for m in ready if not results.get(m.port, (False,))[0]]
            dip_text = self.update_session_dip()
            n_ok = len(ready) - len(failed)
            text = f"DIP {minutes} min set in {n_ok} of {len(ready)} meters · {dip_text}"
            if failed:
                text += " · NOT set: " + "; ".join(failed)
                logging.error(f"set DIP {minutes} min failed: {failed}")
            self.p_meter.show_status(text, "warn" if failed else "ok")
            self.render_meters()

        self._after_job = done
        self.start_job(work, ready, on_msg)
        self.update_buttons()

    def set_rtc(self):
        """Sets the clock (RTC) of every ready (ticked) meter to the PC date / time."""
        s = self.session
        if not s or self.state != "idle" or not self._job_idle():
            return
        ready = s.ready_meters()
        if not ready:
            QMessageBox.information(self, "Set RTC", "No meter is ready. Press 'Check COM ports' first.")
            return
        if not ask(self, "Set RTC in meters",
                   f"Set the clock of {len(ready)} meter(s) ({', '.join(m.port for m in ready)}) to the PC time (Now)"):
                #    f"({datetime.now():%d-%m-%Y %H:%M:%S})?"):
            return
        self.p_meter.drawer.close_drawer()
        io, mt = self.io, s.bench_type
        results = {}
        logging.info(f"set RTC in {[m.port for m in ready]}")
        self.p_meter.show_status(f"Setting the RTC in {len(ready)} meter(s)…", "info")

        def work(m, emit):
            emit("rtcset", m, io.set_rtc(m.port, mt))

        def on_msg(msg):
            kind, m, val = msg
            results[m.port] = (False, val) if kind == "error" else val

        def done():
            failed = [f"{m.port}: {results.get(m.port, (False, 'no answer'))[1]}"
                      for m in ready if not results.get(m.port, (False,))[0]]
            text = f"RTC set in {len(ready) - len(failed)} of {len(ready)} meters"
            if failed:
                text += " · NOT set: " + "; ".join(failed)
                logging.error(f"set RTC failed: {failed}")
            self.p_meter.show_status(text, "warn" if failed else "ok")

        self._after_job = done
        self.start_job(work, ready, on_msg)
        self.update_buttons()

    def set_relay_mode(self):
        """Writes the relay mode chosen in the settings drawer into every ready (ticked) meter and reads it back."""
        s = self.session
        if not s or self.state != "idle" or not self._job_idle():
            return
        mode = self.p_meter.relay_input.currentData()
        ready = s.ready_meters()
        if not ready:
            QMessageBox.information(self, "Set relay mode", "No meter is ready. Press 'Check COM ports' first.")
            return
        if not ask(self, "Set relay mode in meters",
                   f"Write relay mode {mode} into {len(ready)} meter(s) ({', '.join(m.port for m in ready)})?\n\n"
                   "This changes the configuration of the meters."):
            return
        self.p_meter.drawer.close_drawer()
        io, mt = self.io, s.bench_type
        results = {}
        logging.info(f"set relay mode {mode} in {[m.port for m in ready]}")
        self.p_meter.show_status(f"Setting relay mode {mode} in {len(ready)} meter(s)…", "info")

        def work(m, emit):
            emit("relayset", m, io.set_relay_mode(m.port, mode, mt))

        def on_msg(msg):
            kind, m, val = msg
            if kind == "error":
                results[m.port] = (False, None, val)
            else:
                results[m.port] = val
                if val[1] is not None:                 # the mode the meter reads back now
                    m.relay_mode, m.relay_read = val[1], True
            self.render_meters()

        def done():
            failed = [f"{m.port}: {results.get(m.port, (False, None, 'no answer'))[2]}"
                      for m in ready if not results.get(m.port, (False,))[0]]
            n_ok = len(ready) - len(failed)
            text = f"Relay mode {mode} set in {n_ok} of {len(ready)} meters"
            if failed:
                text += " · NOT set: " + "; ".join(failed)
                logging.error(f"set relay mode {mode} failed: {failed}")
            self.p_meter.show_status(text, "warn" if failed else "ok")
            self.render_meters()

        self._after_job = done
        self.start_job(work, ready, on_msg)
        self.update_buttons()

    _dip_from = None          # COM port whose DIP is the session DIP

    def update_session_dip(self):
        """Session DIP = the DIP of the first ready meter (COM port order) that returned one.
        It is used for every test point: reference MD values, test execution, report.
        Returns a short status text."""
        s = self.session
        old = s.dip
        first = next((m for m in s.meters if m.ready and m.dip), None)
        s.dip = first.dip if first else None
        self._dip_from = first.port if first else None
        self.apply_dip()
        if first is None:
            logging.warning("no meter DIP read - MD values stay NA")
            return "DIP not read - MD cannot be calculated"
        text = f"DIP {s.dip:g} min (from {first.port}, used for all test points)"
        other = [f"{m.port} {m.dip:g}" for m in s.meters if m.ready and m.dip and m.dip != s.dip]
        if other:
            text += " · different DIP on " + ", ".join(other)
        if old is not None and old != s.dip and any(r.status == "Done" for r in s.results.values()):
            text += " · DIP changed since the last check, finished results now use the new DIP"
        logging.info(f"session DIP {s.dip:g} min from {first.port}" + (f"; different: {other}" if other else ""))
        return text

    def apply_dip(self):
        """Recalculates every test point's dosage with the session DIP (MD = NA while there is no DIP)
        and, once a DIP is known, stores the values in the test point file."""
        s = self.session
        for tp in s.test_points:
            tp["dosage"] = compute_dosage(tp, s.dip)
        self.p_all.dip = s.dip
        self.p_all._update_preview()
        if s.dip is None:
            return
        fname = self.cfg["test_points"][s.bench_type]
        try:
            data = load_json(fname)
            by_name = {tp["name"]: tp["dosage"] for tp in s.test_points}
            changed = False
            for x in data:
                d = by_name.get(x.get("name"))
                if d is not None and x.get("dosage") != d:
                    x["dosage"] = d
                    changed = True
            if changed:
                config.save_json(fname, data)
                logging.info(f"dosage with DIP {s.dip:g} min stored in {fname}")
        except Exception:  # noqa: BLE001
            logging.exception(f"could not store the calculated dosage in {fname}")

    def new_session(self):
        if self.session and not ask(self, "New session", "Start a new session? Unsaved results will be lost."):
            return
        self.io.close_all()
        if not self.open_bench():
            self.close()

    def show_page(self, idx):
        self.stack.setCurrentIndex(idx)
        if idx < len(self.chips):        # the "all test points" page (3) is not a step chip
            for i, c in enumerate(self.chips):
                c.setProperty("chip", "on" if i == idx else ("done" if i < idx else "1"))
                c.style().unpolish(c)
                c.style().polish(c)
        self.update_buttons()

    def goto_all(self):
        self._all_from = self.stack.currentIndex()     # so Back returns to the page we came from
        self.p_all.dip = self.session.dip
        self.p_all._update_preview()
        self.render_all_tests()
        self.show_page(3)

    def edit_test_point(self):
        tps = self.session.test_points
        idx = self.p_all.table.currentRow()
        if idx < 0 or idx >= len(tps):
            QMessageBox.information(self, "Edit test point", "Select a test point in the table first.")
            return
        if self.state != "idle":
            QMessageBox.information(self, "Test running", "Edit test points when no test is running.")
            return
        self.p_all.start_edit(idx, tps[idx])

    def _save_edited_test_point(self):
        tps = self.session.test_points
        idx = self.p_all.editing
        if idx is None or idx >= len(tps):
            self.p_all.end_edit()
            return
        old_name = tps[idx]["name"]
        tp = self.p_all.build_tp()
        if any(i != idx and x["name"] == tp["name"] for i, x in enumerate(tps)):
            QMessageBox.warning(self, "Already exists", f"A test point named '{tp['name']}' already exists.")
            return
        res = self.session.results.get(idx)
        if res and res.status == "Done" and not ask(
                self, "Edit test point", "This test point already has a result in this session. "
                "Saving the change discards that result. Continue?"):
            return
        tp["dosage"] = compute_dosage(tp, self.session.dip)
        fname = self.cfg["test_points"][self.session.bench_type]
        try:
            data = load_json(fname)
            pos = idx if idx < len(data) and data[idx].get("name") == old_name else \
                next((i for i, x in enumerate(data) if x.get("name") == old_name), None)
            if pos is None:
                raise ValueError(f"'{old_name}' not found in {fname}")
            data[pos] = tp
            config.save_json(fname, data)
        except Exception as e:  # noqa: BLE001
            logging.exception("could not save edited test point")
            QMessageBox.critical(self, "Save failed", f"Could not write {fname}:\n{e}")
            return
        logging.info(f"test point edited in {fname}: {old_name} -> {tp['name']}")
        tps[idx] = tp
        self.session.results.pop(idx, None)            # old result no longer matches this test point
        lst = self.p_test.list
        if lst.count() == len(tps):
            lst.item(idx).setText(tp["name"])
        self.refresh_tp_list()
        self.p_all.end_edit()
        self.render_all_tests()
        self._select_tp(self.cur)

    def add_test_point(self):
        if self.state != "idle":
            QMessageBox.information(self, "Test running", "Add test points when no test is running.")
            return
        if self.p_all.editing is not None:
            return self._save_edited_test_point()
        tp = self.p_all.build_tp()
        if any(x["name"] == tp["name"] for x in self.session.test_points):
            QMessageBox.warning(self, "Already exists", f"A test point named '{tp['name']}' already exists.")
            return
        # calculate the dosage and save the new test point (with dosage) to its config file
        tp["dosage"] = compute_dosage(tp, self.session.dip)
        fname = self.cfg["test_points"][self.session.bench_type]
        try:
            data = load_json(fname)
            data.append(tp)
            config.save_json(fname, data)          # stays encrypted
        except Exception as e:  # noqa: BLE001
            logging.exception("could not save new test point")
            QMessageBox.critical(self, "Save failed", f"Could not write {fname}:\n{e}")
            return
        logging.info(f"test point added to {fname}: {tp['name']}")
        self.session.test_points.append(tp)
        lst = self.p_test.list
        if lst.count() == len(self.session.test_points) - 1:
            lst.addItem(QListWidgetItem(tp["name"]))
            self.refresh_tp_list()
        self.render_all_tests()

    def remove_test_point(self):
        tps = self.session.test_points
        idx = self.p_all.table.currentRow()
        if idx < 0 or idx >= len(tps):
            QMessageBox.information(self, "Remove test point", "Select a test point in the table first.")
            return
        if self.state != "idle":
            QMessageBox.information(self, "Test running", "Remove test points when no test is running.")
            return
        if len(tps) <= 1:
            QMessageBox.warning(self, "Remove test point", "At least one test point must remain.")
            return
        name = tps[idx]["name"]
        res = self.session.results.get(idx)
        self.p_all.end_edit()                            # an edit in progress would point at the wrong row
        extra = "\n\nIts result in this session will be discarded." if res and res.status == "Done" else ""
        if not ask(self, "Remove test point", f"Remove '{name}' from the test point config?{extra}"):
            return
        # remove from the encrypted config file first
        fname = self.cfg["test_points"][self.session.bench_type]
        try:
            data = load_json(fname)
            pos = idx if idx < len(data) and data[idx].get("name") == name else                 next((i for i, x in enumerate(data) if x.get("name") == name), None)
            if pos is None:
                raise ValueError(f"'{name}' not found in {fname}")
            del data[pos]
            config.save_json(fname, data)
        except Exception as e:  # noqa: BLE001
            logging.exception("could not remove test point")
            QMessageBox.critical(self, "Remove failed", f"Could not update {fname}:\n{e}")
            return
        logging.info(f"test point removed from {fname}: {name}")
        del tps[idx]
        # results are keyed by test point index - shift them
        self.session.results = {(i - 1 if i > idx else i): r
                                for i, r in self.session.results.items() if i != idx}
        if self.cur > idx:
            self.cur -= 1
        self.cur = min(self.cur, len(tps) - 1)
        lst = self.p_test.list                      # rebuild the Test points list
        lst.blockSignals(True)
        lst.clear()
        for tp in tps:
            lst.addItem(QListWidgetItem(tp["name"]))
        lst.setCurrentRow(self.cur)
        lst.blockSignals(False)
        self.refresh_tp_list()
        self.render_all_tests()

    def render_all_tests(self):
        short = {r[0]: r[1] for r in REGISTERS}
        tps = self.session.test_points
        t = self.p_all.table
        t.setRowCount(len(tps))
        for r, tp in enumerate(tps):
            chk = tp.get("check", {})
            dz = tp.get("dosage", {})
            row = [str(r + 1), tp.get("name", ""), tp.get("channel", ""), tp.get("direction", ""),
                   tp.get("voltage", ""), tp.get("current", ""), tp.get("pf", ""),
                   tp.get("test_minutes", "—")]
            row += ["NA" if dz.get(k, "—") is None else dz.get(k, "—") for k in DOSAGE_KEYS]
            row.append("Enabled" if tp.get("md_reset") else "Disabled")
            row += [", ".join(short.get(k, k) for k in chk.get(m, [])) or "—" for m in ("Forward", "Net")]
            for c, v in enumerate(row):
                t.setItem(r, c, item(v))

    def update_buttons(self):
        on_test = self.stack.currentIndex() == 1
        idle = self.state == "idle"
        self.p_meter.go.setVisible(self.ports_checked and self._job_idle())
        self.btn_comcheck.setVisible(on_test)
        self.btn_comcheck.setEnabled(idle and self._job_idle())     # not while a test is running
        self.btn_check.setVisible(self.stack.currentIndex() == 0)
        self.btn_start.setVisible(on_test)
        self.btn_stop.setVisible(on_test)
        can_batch = idle and self._job_idle()             # not while a test or a meter reading is running
        self.btn_batch.setVisible(bool(self.session) and self.stack.currentIndex() != 3)
        self.btn_batch.setEnabled(can_batch)
        self.p_report.batch.setEnabled(can_batch)
        # not while a meter reading of an earlier (stopped) run is still finishing - it still holds the COM port
        self.btn_start.setEnabled(on_test and idle and self._job_idle()
                                  and bool(self.session and self.session.test_meters()))
        self.btn_stop.setEnabled(on_test and not idle)
        self.p_test.final_now.setEnabled(self.state == "running")
        self.p_test.to_report.setEnabled(idle and bool(self.session and any(
            r.status == "Done" for r in self.session.results.values())))
        self.p_test.list.setEnabled(idle)
        self.p_meter.go.setEnabled(bool(self.session and self.session.test_meters()) and self._job_idle()
                                     and self.ports_checked)
        self.btn_check.setEnabled(bool(self.session) and self._job_idle())
        can_set = bool(self.session and self.session.ready_meters()) and idle and self._job_idle()
        self.p_meter.set_dip_btn.setEnabled(can_set)
        self.p_meter.dip_input.setEnabled(can_set)
        self.p_meter.set_relay_btn.setEnabled(can_set)
        self.p_meter.set_rtc_btn.setEnabled(can_set)
        self.p_meter.relay_input.setEnabled(can_set)
        self.p_meter.settings_btn.setEnabled(bool(self.session) and idle and self._job_idle())
        pick = bool(self.session) and not self._port_selection_locked()
        self.p_meter.select_all.setEnabled(pick)
        self.p_meter.refresh_btn.setEnabled(pick)

    def _job_idle(self):
        """True when no meter-reading job is running - including a stopped one that is still finishing."""
        return (self.job is None or not self.job.isRunning()) and not any(j.isRunning() for j in self._old_jobs)

    def start_job(self, fn, items, handler):
        self.job_tag += 1
        tag = self.job_tag
        if self.job is not None and self.job.isRunning():
            self._old_jobs.append(self.job)   # keep a reference until it ends
        self._old_jobs = [j for j in self._old_jobs if j.isRunning()]
        self.job = Job(fn, items, tag)
        self.job.progress.connect(lambda msg: handler(msg[1:]) if msg[0] == self.job_tag else None)
        self.job.finished.connect(lambda: self._job_done(tag))
        self.job.start()
        return tag

    def _job_done(self, tag):
        if tag != self.job_tag:
            # a job that was stopped (its results are ignored) has now really ended -> its COM port is free again
            txt = self.p_test.sub.text()
            if self._job_idle() and " · finishing the current meter reading" in txt:
                self.p_test.sub.setText(txt.split(" · finishing")[0] + " · press Start test to run again")
            self.update_buttons()
            return
        cb = self._after_job
        self._after_job = None
        if cb:
            cb()
        self.update_buttons()

    _after_job = None
    _old_jobs = []

    # ------------------------------------------------------------ meter check
    def run_meter_check(self, meters):
        t = self.p_meter.table
        if t.rowCount() != len(self.session.meters):
            t.setRowCount(len(self.session.meters))
        for m in meters:
            m.reset()
        self.render_meters()
        self.p_meter.show_status("Checking meters…", "info")
        self.p_meter.set_issues([])

        io = self.io
        mt = self.session.bench_type      # "1P" / "3P"

        def check(m, emit):
            ok = io.open_port(m.port, mt)
            emit("connected", m, ok)
            if not ok:
                emit("reason", m, io.fail_reason(m.port))      # why: port not opened / no response / ...
                shown = io.read_serial(m.port, mt)             # wrong PCBA prefix: the serial read is still shown
                if shown:
                    emit("serial", m, shown)
                return
            on = io.is_on(m.port)
            emit("on", m, on)
            if not on:
                return
            emit("serial", m, io.read_serial(m.port, mt))
            emit("meter_serial", m, io.read_meter_serial(m.port, mt))
            emit("mode", m, io.read_mode(m.port, mt))
            emit("dip", m, io.read_dip(m.port, mt))          # DIP is read from every meter in the same check
            emit("relay_mode", m, io.read_relay_mode(m.port, mt))

        def on_msg(msg):
            kind, m, val = msg
            if kind == "reason":
                m.error = val or "COM port is available, but no meter is connected to it (no data received)"
            elif kind == "error":
                m.error = val
                if m.connected is None:
                    m.connected = False
                elif m.on is None:
                    m.on = False
            elif kind == "dip":
                m.dip, m.dip_read = val, True
            elif kind == "relay_mode":
                m.relay_mode, m.relay_read = val, True
            else:
                setattr(m, kind, val)
            self.render_meters()

        def done():
            n_ok = len(self.session.test_meters())                    # complete meters: they go to the tests
            n_part = len(self.session.ready_meters()) - n_ok          # answered, but data missing: not used
            dip_text = self.update_session_dip()
            n_all = sum(m.selected for m in self.session.meters)
            issues = self._meter_issues()
            level = "err" if n_ok == 0 else ("ok" if n_ok == n_all and self.session.dip and not issues else "warn")
            head = f"{n_ok} ready" + (f" · {n_part} partial (not used in tests)" if n_part else "") \
                   + f" · {n_all - n_ok - n_part} skipped"
            if n_ok:
                head += f" · {dip_text}"                 # the DIP text only makes sense when a meter is ready
            self.p_meter.show_status(head, level)
            self.p_meter.set_issues(issues)
            self.render_meters()

        self._after_job = done
        self.start_job(check, meters, on_msg)
        self.update_buttons()

    def _meter_issues(self):
        """[(port, severity, text)] - one entry per problem, each with its own message:
        not ready (port not opened / no response / wrong serial / communication error) and, for ready meters,
        DIP / relay mode not read. severity: 'err' blocks the meter, 'warn' does not."""
        out = []
        for m in self.session.meters:
            if not m.selected:
                continue
            if not m.ready:
                if m.connected is None and not m.error:
                    continue                                # not checked yet
                out.append((m.port, "err", m.error or "COM port is available, but no meter is connected to it (no data received) - check the meter cable and power"))
            elif m.dip_read and m.relay_read and not m.complete:
                out.append((m.port, "err", "Partial - not read: " + ", ".join(self._missing_data(m))
                            + " · this meter is not used in the tests"))
        return out

    def update_meter_summary(self):
        s, t = self.session, self.p_meter.tiles
        if not s:
            return
        chosen = [m for m in s.meters if m.selected]
        failed = sum(1 for m in chosen if m.connected is False or m.on is False or m.error)
        t["ready"].val.setText(f"{len(s.test_meters())} / {len(chosen)}")
        t["skipped"].val.setText(str(failed) if self.ports_checked else "—")
        t["dip"].val.setText(f"{s.dip:g}" if s.dip else "—")

    def render_meters(self):
        self.update_meter_summary()
        t = self.p_meter.table
        self._rendering = True                 # setItem fires itemChanged: not a click on a tick box
        try:
            self._render_meter_rows(t)
        finally:
            self._rendering = False
        chosen = sum(m.selected for m in self.session.meters)
        pm = self.p_meter
        pm.select_all.setChecked(bool(self.session.meters) and chosen == len(self.session.meters))
        pm.sel_count.setText(f"{chosen} of {len(self.session.meters)} selected")

    _rendering = False

    @staticmethod
    def _missing_data(m):
        """names of the data items of the COM port check that could not be read from this meter"""
        miss = []
        if not m.serial:
            miss.append("PCBA serial")
        if not m.meter_serial:
            miss.append("Meter serial no.")
        if not m.mode:
            miss.append("Mode")
        if not m.dip:
            miss.append("DIP")
        if m.relay_mode is None:
            miss.append("Relay mode")
        return miss

    def _connected_cell(self, m, finished, flag):
        """Connected column with three outcomes:
        Yes     - connected and every data item was read (PCBA serial, meter serial, mode, DIP, relay mode)
        Partial - the meter answered, but one or more data items are missing (the tooltip lists them)
        No      - the COM port could not be checked (not opened / no meter / wrong PCBA ...)"""
        if not finished:
            return flag(None, "Yes", "No")                     # still reading: "…"
        if not m.connected or m.on is False:
            cell = item("No", C_FAIL)
            if m.error:
                cell.setToolTip(m.error)
            return cell
        miss = self._missing_data(m)
        if m.error and not miss:
            miss = ["data read error"]
        if miss:
            cell = item("Partial", C_PART, bold=True)
            cell.setToolTip("Not read: " + ", ".join(miss) + (f"\n{m.error}" if m.error else ""))
            return cell
        return item("Yes", C_PASS)

    def _render_meter_rows(self, t):
        for r, m in enumerate(self.session.meters):
            port_item = item(m.port)
            port_item.setFlags((port_item.flags() | Qt.ItemIsUserCheckable) & ~Qt.ItemIsEditable)
            port_item.setCheckState(Qt.Checked if m.selected else Qt.Unchecked)
            t.setItem(r, 0, port_item)

            def flag(v, yes, no):
                if v is None:
                    return item("…" if self.ports_checked else "—", C_NEU)
                return item(yes, C_PASS) if v else item(no, C_FAIL)
            t.setItem(r, 1, item(m.serial or ("…" if m.on and not m.error else "—")))
            t.setItem(r, 2, item(m.meter_serial or ("…" if m.on and not m.error and m.mode is None else "—")))
            # only the Connected column (the last one) is coloured; the other columns are plain text
            if not m.connected:
                relay_item = item("—")
            elif m.on is False:
                relay_item = item("No response")                  # the meter did not answer the port check
            elif m.relay_mode is not None:
                relay_item = item(f"Mode {m.relay_mode}")
            elif m.relay_read:
                relay_item = item("NA")
                relay_item.setToolTip("The relay mode could not be read from this meter (see the log file)")
            else:
                relay_item = item("…" if m.on and not m.error else "—")
            t.setItem(r, 3, relay_item)
            t.setItem(r, 4, item(m.mode or ("…" if m.on and not m.error else "—")))
            if m.dip:
                dip_item = item(f"{m.dip:g}", bold=bool(self.session.dip) and m.port == self._dip_from)
            elif m.dip_read:
                dip_item = item("NA")
                dip_item.setToolTip("The DIP could not be read from this meter (see the log file)")
            else:
                dip_item = item("…" if m.on and not m.error else "—")
            t.setItem(r, 5, dip_item)
            # Connected is the last column to fill: shown only when the meter's whole check has finished
            # (no connection / no response / error, or the DIP and relay mode reads are both done)
            finished = (m.connected is False or m.on is False or bool(m.error)
                        or (m.connected and m.dip_read and m.relay_read))
            t.setItem(r, 6, self._connected_cell(m, finished, flag))

    # ------------------------------------------------------------ test points
    def goto_tests(self):
        lst = self.p_test.list
        if lst.count() != len(self.session.test_points):
            lst.clear()
            for tp in self.session.test_points:
                lst.addItem(QListWidgetItem(tp["name"]))
            lst.setCurrentRow(self.cur)
        self.refresh_tp_list()
        self.show_page(1)
        self._select_tp(self.cur)

    def refresh_tp_list(self):
        lst = self.p_test.list
        if lst.count() != len(self.session.test_points):
            return          # list not built yet (Test points page not opened) - goto_tests builds it
        done = 0
        for i, tp in enumerate(self.session.test_points):
            res = self.session.results.get(i)
            st = res.status if res else "Pending"
            done += st == "Done"
            it = lst.item(i)
            ch = "Phase" if tp["channel"] == "A" else "Neutral"
            sub = f"{ch} · {tp['direction']} · {tp['current']} · PF {tp['pf']}"
            it.setData(TP_ROLE, {"idx": i, "name": tp["name"], "sub": sub, "status": st})
            it.setToolTip(f"{tp['name']}  [{st}]\n{sub}")
        n = len(self.session.test_points)
        self.p_test.progress.setText(f"{done} of {n} done")
        self.p_test.bar.setMaximum(max(n, 1))
        self.p_test.bar.setValue(done)
        self._update_header_chips()
        self.p_test.pct.setText(f"{round(100 * done / n) if n else 0}%")
        self.apply_tp_filter()
        lst.viewport().update()

    def _update_header_chips(self):
        """eyebrow, status chip and channel chip of the execution header (for the selected test point)"""
        p = self.p_test
        tps = self.session.test_points if self.session else []
        if not (0 <= self.cur < len(tps)):
            return
        tp = tps[self.cur]
        res = self.session.results.get(self.cur)
        st = res.status if res else "Pending"
        p.eyebrow.setText(f"TEST POINT {self.cur + 1} OF {len(tps)}")
        p.st_chip.setText(f"●  {st}")
        p.st_chip.setProperty("st", st)
        p.st_chip.style().unpolish(p.st_chip)
        p.st_chip.style().polish(p.st_chip)
        ch = "Phase" if tp.get("channel") == "A" else "Neutral"
        p.ch_chip.setText(f"{ch} · {tp.get('direction', '')}")

    def apply_tp_filter(self):
        """All / Pending / Done filter of the drawer (Pending also shows Running and Stopped)."""
        lst = self.p_test.list
        mode = self.p_test.flt.checkedId()
        for i in range(lst.count()):
            d = lst.item(i).data(TP_ROLE) or {}
            st = d.get("status", "Pending")
            lst.item(i).setHidden((mode == 1 and st == "Done") or (mode == 2 and st != "Done"))

    def _select_tp(self, row):
        if row < 0 or not self.session:
            return
        self.cur = row
        tp = self.session.test_points[row]
        p = self.p_test
        p.title.setText(tp["header"])
        p.md_reset_lbl.setText("MD reset: Enabled" if tp.get("md_reset") else "MD reset: Disabled")
        self._update_header_chips()
        res = self.session.results.get(row)
        if self.state == "idle":
            if res and res.status == "Done":
                p.sub.setText(f"Done · {res.t_from:%H:%M} → {res.t_to:%H:%M}" + ("  (early read)" if res.early else ""))
                p.blocks.button(3).setChecked(True)
            else:
                p.sub.setText("Selected · press Start test · " + (f"DIP {self.session.dip:g} min"
                              if self.session.dip else "DIP not read (check the COM ports)"))
                p.blocks.button(0).setChecked(True)
            p.timer.setText("--:--")
        self._show_reference()
        p.tiles["limit"].val.setText(f"{self.session.limit('default'):g}")
        self.render_test_table()
        self.update_buttons()

    def _show_reference(self):
        """Reference tiles of the selected test point. Always shown: once the test has started the values of this run
        (res.dosage), before that the same calculation from the test point's own voltage / current / pf / test time
        and the session DIP (MD shows NA until a DIP has been read from the meters)."""
        if not self.session or not 0 <= self.cur < len(self.session.test_points):
            dz = None
        else:
            res = self.session.results.get(self.cur)
            dz = res.dosage if res and res.dosage else compute_dosage(self.session.test_points[self.cur],
                                                                      self.session.dip)
        for k in DOSAGE_KEYS:
            self.p_test.tiles[k].val.setText(fmt4(dz.get(k)) if dz else "—")

    def render_test_table(self):
        p = self.p_test
        tp = self.session.test_points[self.cur]
        res = self.session.results.get(self.cur) or TPResult()
        meters = self.session.test_meters()
        blk = p.blocks.checkedId()
        t = p.table
        t.setRowCount(len(meters))
        for r, m in enumerate(meters):
            t.setItem(r, 0, item(m.port))
            t.setItem(r, 1, item(m.mode, C_RUN if m.mode == "Forward" else C_NEU))
            ini, fin = res.initial.get(m.serial), res.final.get(m.serial)
            chk = checked_regs(tp, m.mode)
            if blk == 0:
                vals = {k: (fmt4(ini.get(k)) if ini else "—") for k, *_ in REGISTERS}
            elif blk == 1:
                vals = {k: (fmt4(fin.get(k)) if fin else "—") for k, *_ in REGISTERS}
            elif blk == 2:
                d = difference(ini, fin, self.session.dip, md_uses_final(tp)) if ini and fin else {}
                vals = {k: (fmt4(d.get(k)) if d else "—") for k, *_ in REGISTERS}
            else:
                e = errors(tp, m.mode, difference(ini, fin, self.session.dip, md_uses_final(tp)), res.dosage) if ini and fin else {}
                vals = {}
                for k, *_ in REGISTERS:
                    if not e:
                        vals[k] = "—"
                    elif k not in chk:
                        vals[k] = "NA"
                    else:
                        vals[k] = e[k]
            for c, (k, *_) in enumerate(REGISTERS, start=2):
                v = vals[k]
                if blk == 3 and is_num(v):
                    ok = abs(v) <= self.session.limit(k)
                    t.setItem(r, c, item(f"{v:+.2f}", C_PASS if ok else C_FAIL))
                else:
                    t.setItem(r, c, item(v))
                    if v == "NA" or (blk < 3 and k not in chk):
                        t.item(r, c).setForeground(QColor("#9aa7b6"))
            # status column - follows the selected tab
            sc = 2 + len(REGISTERS)
            failed = m.serial in res.read_errors
            if blk == 0:                                        # Initial tab: has the initial reading been taken?
                if ini is not None:
                    cell = item("Read", C_PASS)
                elif failed:
                    cell = item("Read failed", C_FAIL)
                elif self.state == "initial":
                    cell = item("Reading…", C_RUN)
                else:
                    cell = item("—")
            elif blk == 1:                                      # Final tab: Running until the final reading is taken
                if fin is not None:
                    cell = item("Read", C_PASS)
                elif failed:
                    cell = item("Read failed", C_FAIL)
                elif self.state == "final":
                    cell = item("Reading…", C_RUN)
                elif ini is not None:
                    cell = item("Running", C_RUN)
                else:
                    cell = item("—")
            else:                                               # Difference / % Error tabs: the result
                if failed:
                    cell = item("Read failed", C_FAIL)
                elif self.state == "initial" and ini is None:
                    cell = item("Reading…", C_RUN)
                elif self.state == "final" and fin is None:
                    cell = item("Reading…", C_RUN)
                elif ini is not None and fin is not None:
                    ok, _ = meter_verdict(self.session, tp, res, m)
                    cell = item("PASS" if ok else "FAIL", C_PASS if ok else C_FAIL, bold=True)
                elif ini is not None and self.state == "running":
                    cell = item("Running", C_RUN)
                elif ini is not None:
                    cell = item("Read", C_PASS)
                else:
                    cell = item("—")
            t.setItem(r, sc, cell)

    # ---- Start test -> initial reading
    def start_test(self):
        if not self._job_idle():
            return          # the previous (stopped) meter reading is still finishing
        if not self.session.dip:
            QMessageBox.warning(self, "DIP not read",
                                "The DIP has not been read from a meter, so MD values cannot be decided.\n\n"
                                "Go back to the COM port check and check the ports again.")
            return
        tp_i = self.cur
        tp = self.session.test_points[tp_i]
        if not test_fits_dip(self.session.dip, tp["test_minutes"]):
            QMessageBox.warning(self, "Test time too long for the DIP",
                                f"Test time {float(tp['test_minutes']):g} min + 1 min does not fit in the DIP "
                                f"({self.session.dip:g} min), so Bench ready could never be valid.\n\n"
                                f"Change the test time of this test point (View all test points > Edit) "
                                f"to less than {self.session.dip - 1:g} min.")
            return
        res = self.session.results.get(tp_i)
        if res and res.status == "Done" and not ask(self, "Re-run test point",
                                                    "This test point is already done. Run it again and overwrite?"):
            return
        self.session.results[tp_i] = TPResult(status="Running", t_from=datetime.now())
        self.state = "initial"
        self.p_test.blocks.button(0).setChecked(True)
        self.p_test.sub.setText("Taking initial reading…")
        self._show_reference()
        self.refresh_tp_list()
        self.update_buttons()
        self._read_all("initial", self._after_initial)      # then the "Set bench" popup

    def _read_all(self, which, then):
        res = self.session.results[self.cur]
        io = self.io
        with_md = which == "final"      # the initial MD is read after Bench ready (see _md_initial)
        tp = self.session.test_points[self.cur]

        def md_keys_of(m):              # only the MD registers (import / export) this test point checks for the meter's mode
            return [k for k in checked_regs(tp, m.mode) if k.startswith("md_")]

        def read(m, emit):
            emit(m, io.read_registers(m.port, m.mode, with_md=with_md, md_keys=md_keys_of(m)))

        def on_msg(msg):
            if msg[0] == "error":
                _, m, err = msg
                res.read_errors[m.serial] = err
            else:
                m, regs = msg
                getattr(res, which)[m.serial] = regs
            n = len(getattr(res, which)) + len(res.read_errors)
            self.p_test.sub.setText(f"Taking {which} reading… {n} / {len(self.session.test_meters())}")
            self.render_test_table()

        # the final reading skips the meters whose initial reading failed: no valid difference is possible for them
        todo = [m for m in self.session.test_meters() if not (which == "final" and m.serial in res.read_errors)]
        if which == "final" and len(todo) < len(self.session.test_meters()):
            logging.info(f"final reading skipped for {len(self.session.test_meters()) - len(todo)} meter(s) "
                         f"whose initial reading failed")
        self._after_job = then
        self.start_job(read, todo, on_msg)
        self.render_test_table()
        self.update_buttons()

    def _after_initial(self):
        if self.state != "initial":
            return
        res = self.session.results[self.cur]
        if not res.initial:
            QMessageBox.critical(self, "Initial reading failed", "No meter could be read. Test stopped.")
            return self._discard("Stopped")
        # some meters could not be read: tell which ones (and why) BEFORE the Set bench popup
        failed = [(m.port, res.read_errors[m.serial]) for m in self.session.test_meters() if m.serial in res.read_errors]
        if failed:
            n_all = len(self.session.test_meters())
            logging.error(f"initial reading failed on {len(failed)} of {n_all} meter(s): {failed}")
            lines = "\n".join(f"{p}: {r[len(p) + 2:] if r.startswith(p + ': ') else r}" for p, r in failed[:15])
            more = f"\n… and {len(failed) - 15} more (see the log file)" if len(failed) > 15 else ""
            QMessageBox.warning(
                self, "Some meters could not be read",
                f"{len(failed)} of {n_all} meters could not be read:\n\n{lines}{more}\n\n"
                f"The test continues with the other {n_all - len(failed)} meter(s). The failed meters are left out "
                f"(not read again in the final reading) and shown as 'Read failed'.")
            if self.state != "initial":                  # Stop pressed while the popup was open
                return
        # initial reading is in -> popup: the operator sets the bench and presses Bench ready
        self.state = "bench"
        self.p_test.sub.setText("Initial reading taken · set the bench, then press Bench ready")
        self.render_test_table()
        self.update_buttons()
        dip = self.session.dip
        dlg = BenchDialog(self, self.session.test_points[self.cur], dip)
        accepted = dlg.exec_() == QDialog.Accepted
        dlg.deleteLater()
        if not accepted:
            return self._discard("Stopped")
        # "Bench ready" pressed: the test time + 1 minute must still fit in the DIP period, otherwise the test is
        # invalid and restarts
        now = datetime.now()
        tmin = float(self.session.test_points[self.cur]["test_minutes"])
        ok, p_start, p_end, latest = bench_ready_check(now, dip, tmin)
        logging.info(f"Bench ready at {now:%H:%M:%S}, DIP {dip:g} min, test time {tmin:g} min, "
                     f"period {p_start:%H:%M:%S}-{p_end:%H:%M:%S}, latest {latest:%H:%M:%S} "
                     f"-> {'valid' if ok else 'INVALID, test restarted'}")
        if not ok:
            QMessageBox.warning(
                self, "Invalid DIP time - restart test",
                f"Bench ready was pressed at {now:%H:%M:%S}, too late in the DIP period "
                f"{p_start:%H:%M:%S} - {p_end:%H:%M:%S} (DIP {dip:g} min).\n"
                f"The test time ({tmin:g} min) + 1 min must fit before the period end, so it must be pressed "
                f"before {latest:%H:%M:%S}.\n\n"
                f"The test has to be restarted: press OK, then press Start test again and press Bench ready "
                f"early in the next DIP period (starts at {p_end:%H:%M:%S}).")
            return self._discard("Pending", "Invalid DIP time")
        self._md_initial()

    # ---- bench ready -> (MD reset) -> initial MD -> timer
    def _md_initial(self):
        """After Bench ready: MD reset first when the test point has it enabled, then the initial MD of every meter
        that has an initial energy reading. The timer starts when this is done."""
        tp = self.session.test_points[self.cur]
        res = self.session.results[self.cur]
        reset = bool(tp.get("md_reset"))
        io = self.io
        meters = [m for m in self.session.test_meters() if m.serial in res.initial]

        def md_keys_of(m):              # only the MD registers (import / export) this test point checks for the meter's mode
            return [k for k in checked_regs(tp, m.mode) if k.startswith("md_")]
        self.state = "md"
        self.p_test.sub.setText(("Resetting MD, then reading initial MD…" if reset else "Reading initial MD…"))
        self.update_buttons()

        def work(m, emit):
            if reset and not io.md_reset(m.port):
                raise RuntimeError(f"{m.port}: MD reset failed")
            emit(m, io.read_md(m.port))

        def on_msg(msg):
            if msg[0] == "error":
                _, m, err = msg
                res.read_errors[m.serial] = err
                res.initial.pop(m.serial, None)
            else:
                m, md = msg
                for k in md_keys_of(m):
                    res.initial[m.serial][k] = md.get(k)
            self.render_test_table()

        def done():
            if self.state != "md":
                return
            if not res.initial:
                QMessageBox.critical(self, "MD reset failed", "No meter could be prepared. Test stopped.")
                return self._discard("Stopped")
            self._bench_ready(datetime.now())

        self._after_job = done
        self.start_job(work, meters, on_msg)

    # ---- bench ready -> timer
    def _bench_ready(self, now):
        tp = self.session.test_points[self.cur]
        res = self.session.results[self.cur]
        dip = self.session.dip        # read from the first meter at the COM port check, same for every test point
        # the timer runs for the meter DIP, from Bench ready; the final reading is taken when it ends.
        # From / To in the report are the DIP period this test belongs to.
        self.t_end = now + timedelta(minutes=float(dip))
        res.t_from, res.t_to = dip_window(now, dip)
        # the test time set by the user (test_minutes) is only used for the reference values:
        # energy for that time, MD = energy * 60 / DIP. It does not change until the user changes the test time.
        res.minutes = float(tp["test_minutes"])
        res.dosage = compute_dosage(tp, dip, res.minutes)
        self._show_reference()
        logging.info(f"reference for {res.minutes:g} min (test time) with DIP {dip:g} min: {res.dosage}")
        logging.info(f"timer {dip:g} min: {now:%H:%M:%S} -> final reading at {self.t_end:%H:%M:%S}")
        self.io.begin_run(tp)
        self.state = "running"
        self.render_test_table()                     # status column: Read -> Running
        self.p_test.sub.setText(f"Bench running · timer {dip:g} min (DIP) · "
                                f"final reading at {self.t_end:%H:%M:%S}")
        self.p_test.timer.total = max(1, int((self.t_end - datetime.now()).total_seconds()))
        self.tick.start(1000)
        self._tick()
        self.update_buttons()

    def _tick(self):
        rem = max(0, int((self.t_end - datetime.now()).total_seconds()))
        self.p_test.timer.setText(f"{rem // 60:02d}:{rem % 60:02d}")
        if rem == 0:
            self.tick.stop()
            self._final_read()

    def final_now(self):
        if ask(self, "Early final reading",
               "Take the final reading now? This test point will be marked EARLY in the report."):
            self.session.results[self.cur].early = True
            self.tick.stop()
            self._final_read()

    def _final_read(self):
        self.state = "final"
        self.p_test.timer.setText("00:00")
        self.p_test.blocks.button(1).setChecked(True)
        self._read_all("final", self._after_final)

    def _after_final(self):
        if self.state != "final":
            return
        res = self.session.results[self.cur]
        res.status = "Done"
        self.state = "idle"
        self.p_test.blocks.button(3).setChecked(True)
        n_pass = sum(1 for m in self.session.test_meters()
                     if meter_verdict(self.session, self.session.test_points[self.cur], res, m)[0])
        self.p_test.sub.setText(f"Complete · {n_pass} / {len(self.session.test_meters())} pass")
        self.render_test_table()
        self.refresh_tp_list()
        nxt = next((i for i in range(len(self.session.test_points))
                    if (self.session.results.get(i) or TPResult()).status != "Done"), None)
        self.update_buttons()
        if nxt is None:
            QMessageBox.information(self, "All test points done", "All test points are complete. Opening the report.")
            self.goto_report()
        else:
            self.p_test.list.setCurrentRow(nxt)

    # ---- Stop test
    def stop_test(self):
        if not ask(self, "Stop test", "Stop this test point? Its readings will be discarded so it can be run again."):
            return
        self._discard("Stopped")

    def _discard(self, status, why="Stopped"):
        """Back to the start (press Start test again). Readings are dropped. `status` is shown in the list."""
        self.tick.stop()
        self.job_tag += 1          # ignore results from a running read
        self._after_job = None
        self.io.cancel_run()
        self.session.results[self.cur] = TPResult(status=status)
        self.state = "idle"
        self.p_test.timer.setText("--:--")
        self.p_test.sub.setText(f"{why} · press Start test to run again" if self._job_idle()
                                else f"{why} · finishing the current meter reading, then you can start again")
        self._show_reference()
        self.refresh_tp_list()
        self.render_test_table()
        self.update_buttons()

    # ------------------------------------------------------------ report
    def goto_report(self):
        s = self.session
        tabs = self.p_report.tabs
        tabs.clear()
        meters = s.test_meters()
        done = [(i, tp) for i, tp in enumerate(s.test_points)
                if i in s.results and s.results[i].status == "Done"]

        summ = QTableWidget(len(meters), 3 + len(done))
        summ.setHorizontalHeaderLabels(["Meter Sr. No.", "Mode"] + [tp["name"] for _, tp in done] + ["Overall"])
        for r, m in enumerate(meters):
            summ.setItem(r, 0, item(m.meter_serial or "NA"))      # meter serial number (not the PCB serial)
            summ.setItem(r, 1, item(m.mode))
            all_ok = True
            for j, (i, tp) in enumerate(done):
                res = s.results[i]
                ok, failed = meter_verdict(s, tp, res, m)
                all_ok &= bool(ok)
                kreg = next((k for k in checked_regs(tp, m.mode) if k.startswith("kwh")), None)
                txt = "Read failed"
                if m.serial in res.final and m.serial not in res.read_errors and kreg:
                    e = errors(tp, m.mode, difference(res.initial[m.serial], res.final[m.serial], s.dip, md_uses_final(tp)), res.dosage)[kreg]
                    txt = f"{e:+.2f}" if is_num(e) else "NA"
                it = item(txt, C_PASS if ok else C_FAIL)
                if failed:
                    it.setToolTip("Failed: " + ", ".join(failed))
                summ.setItem(r, 2 + j, it)
            summ.setItem(r, 2 + len(done), item("PASS" if all_ok else "FAIL", C_PASS if all_ok else C_FAIL, bold=True))
        self._fmt_table(summ)
        tabs.addTab(summ, "Summary")

        for i, tp in done:
            tabs.addTab(self._tp_report_table(tp, s.results[i], meters), tp["name"])
        self.show_page(2)

    def _tp_report_table(self, tp, res, meters):
        w = QWidget()
        v = QVBoxLayout(w)
        h = QLabel(tp["header"] + ("  (EARLY READ)" if res.early else ""))
        h.setObjectName("h2")
        v.addWidget(h)
        d = res.dosage or tp["dosage"]
        sub = QLabel("Dosage  " + " · ".join(f"{DOSAGE_LABELS[k]} {'NA' if d[k] is None else format(d[k], 'g')}" for k in DOSAGE_KEYS)
                     + f"     From {res.t_from:%d-%m %H:%M}  To {res.t_to:%d-%m %H:%M}")
        sub.setObjectName("muted")
        v.addWidget(sub)
        rows = []
        for label in ("Initial Reading", "Final Reading", "Difference Reading", "%Error"):
            for m in meters:
                rows.append((label, m))
        t = QTableWidget(len(rows), 3 + len(REGISTERS))
        t.setHorizontalHeaderLabels(["Block", "Meter Sr. No.", "Mode"] + [r[1] for r in REGISTERS])
        for r, (label, m) in enumerate(rows):
            ini, fin = res.initial.get(m.serial), res.final.get(m.serial)
            t.setItem(r, 0, item(label, QColor("#fce4d6")))
            t.setItem(r, 1, item(m.serial))
            t.setItem(r, 2, item(m.mode))
            if label.startswith("Initial"):
                vals = {k: fmt4(ini.get(k)) if ini else "NA" for k, *_ in REGISTERS}
            elif label.startswith("Final"):
                vals = {k: fmt4(fin.get(k)) if fin else "NA" for k, *_ in REGISTERS}
            elif label.startswith("Diff"):
                dd = difference(ini, fin, self.session.dip, md_uses_final(tp)) if ini and fin else {}
                vals = {k: fmt4(dd.get(k)) for k, *_ in REGISTERS}
            else:
                e = errors(tp, m.mode, difference(ini, fin, self.session.dip, md_uses_final(tp)), res.dosage) if ini and fin else {}
                vals = {k: e.get(k, "NA") for k, *_ in REGISTERS}
            for c, (k, *_) in enumerate(REGISTERS, start=3):
                val = vals[k]
                if is_num(val):
                    ok = abs(val) <= self.session.limit(k)
                    t.setItem(r, c, item(f"{val:.2f}", C_PASS if ok else C_FAIL))
                else:
                    t.setItem(r, c, item(val if val is not None else "NA"))
        self._fmt_table(t)
        v.addWidget(t, 1)
        return w

    @staticmethod
    def _fmt_table(t):
        t.verticalHeader().setVisible(False)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        t.horizontalHeader().setStretchLastSection(True)

    def export(self):
        s = self.session
        out_dir = os.path.join(BASE_DIR, REPORT_DIR)
        os.makedirs(out_dir, exist_ok=True)
        name = f"{s.bench_type}_Dial_Test_{s.bench.replace(' ', '')}_{datetime.now():%Y-%m-%d_%H%M}.xlsx"
        path = os.path.join(out_dir, name)
        try:
            write_report(s, path)
        except PermissionError:
            QMessageBox.critical(self, "Export failed", f"Can't write {name}. Close it in Excel and try again.")
            return
        box = QMessageBox(self)
        box.setWindowTitle("Report saved")
        box.setText(f"Report saved\n\n{path}")
        open_btn = box.addButton("Open folder", QMessageBox.ActionRole)
        box.addButton("OK", QMessageBox.AcceptRole)
        box.exec_()
        if box.clickedButton() is open_btn:
            QDesktopServices.openUrl(QUrl.fromLocalFile(out_dir))

    def closeEvent(self, e):
        if self.state != "idle" and not ask(self, "Exit", "A test is running. Exit anyway?"):
            e.ignore()
            return
        self.tick.stop()
        self.io.close_all()
        e.accept()


def main():
    try:
        cfg = load_json("config.json")        # read first: it holds "log_mode" (info / debug / off)
    except Exception:
        setup_logging()
        logging.exception("could not read config.json")
        raise
    setup_logging(cfg.get("log_mode"))
    logging.info(f"Dial Test tool version {APP_VERSION}")
    log_config(cfg)                           # the whole config goes to the log file at start
    apply_batch_size(cfg)                     # parallel meters: config.json "batch_size", default 24
    app = QApplication(sys.argv)
    app.setStyleSheet(app_stylesheet())
    app.setFont(QFont("Segoe UI", 10))
    # logo in the window title bar / taskbar (and in every dialog): assets/logo.png
    # square icon (the wide white wordmark gets squashed / invisible on the light title bar)
    logo_path = asset_path("icon.ico")
    if not os.path.exists(logo_path):
        logo_path = asset_path("icon.png")
    if os.path.exists(logo_path):
        app.setWindowIcon(QIcon(logo_path))
        try:                    # own taskbar identity, so Windows shows this icon and not the Python one
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("polarisgrids.dialtest")
        except Exception:
            pass
    w = MainWindow(cfg)
    w.showMaximized()
    if not w.open_bench():
        return 0
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
