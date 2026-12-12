"""The QR Studio window."""
import json
import os
import sys
from dataclasses import asdict

from PySide6.QtCore import QDateTime, QObject, QRectF, QSettings, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QColor, QDesktopServices, QGuiApplication, QImage, QKeySequence, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QCheckBox, QColorDialog, QComboBox, QDateTimeEdit, QDialog, QFileDialog, QFormLayout,
                               QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QProgressDialog,
                               QPushButton, QScrollArea, QSizePolicy, QSlider, QSpinBox, QStackedWidget, QVBoxLayout, QWidget)

from . import __version__, batch, payloads, reader, render, theme

ORG = "QRStudio"
PREVIEW = 520

PRESETS = {
    "Classic black and white": dict(),
    "Smooth navy": dict(fg=(16, 42, 90), body="rounded", eye="rounded"),
    "Forest dots": dict(fg=(20, 90, 50), bg=(244, 250, 244), body="dots", eye="rounded", eye_color=(10, 60, 30)),
    "Sunset gradient": dict(fg=(150, 20, 60), gradient=(20, 30, 120), body="rounded", eye="rounded"),
    "Soft grey squares": dict(fg=(40, 40, 48), bg=(240, 240, 244), body="small", eye="square"),
}


def pil_to_qimage(im):
    im = im.convert("RGBA")
    data = im.tobytes("raw", "RGBA")
    q = QImage(data, im.width, im.height, im.width * 4, QImage.Format_RGBA8888)
    return q.copy()


# ---------------------------------------------------------------- small widgets
class ColorPick(QWidget):
    changed = Signal()

    def __init__(self, rgb, text="Choose..."):
        super().__init__()
        self.rgb = tuple(rgb)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        self.swatch = QLabel()
        self.swatch.setFixedSize(26, 26)
        self.btn = QPushButton(text)
        self.btn.clicked.connect(self.pick)
        h.addWidget(self.swatch)
        h.addWidget(self.btn, 1)
        self.paint()

    def paint(self):
        r, g, b = self.rgb
        self.swatch.setStyleSheet(f"background: rgb({r},{g},{b}); border: 1px solid gray;")

    def set(self, rgb):
        self.rgb = tuple(rgb)
        self.paint()

    def pick(self):
        c = QColorDialog.getColor(QColor(*self.rgb), self, "Choose a colour")
        if c.isValid():
            self.rgb = (c.red(), c.green(), c.blue())
            self.paint()
            self.changed.emit()


class Preview(QWidget):
    def __init__(self):
        super().__init__()
        self.pix = None
        self.setMinimumSize(360, 360)
        self.message = "Type something to make a code."

    def set_image(self, im):
        self.pix = QPixmap.fromImage(pil_to_qimage(im)) if im is not None else None
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), self.palette().alternateBase())
        if self.pix is None:
            p.setPen(self.palette().text().color())
            p.drawText(self.rect(), Qt.AlignCenter | Qt.TextWordWrap, self.message)
            return
        side = min(self.width(), self.height()) - 24
        r = QRectF((self.width() - side) / 2, (self.height() - side) / 2, side, side)
        cell = 12                                           # checkerboard, so you can see transparent parts
        p.setClipRect(r)
        for yy in range(int(side // cell) + 1):
            for xx in range(int(side // cell) + 1):
                c = QColor(255, 255, 255) if (xx + yy) % 2 == 0 else QColor(214, 214, 214)
                p.fillRect(QRectF(r.x() + xx * cell, r.y() + yy * cell, cell, cell), c)
        p.setClipping(False)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.drawPixmap(r.toRect(), self.pix)


class Form(QWidget):
    """The text boxes for one kind of content. .text() gives the exact text for the QR code."""
    changed = Signal()

    def __init__(self, kind):
        super().__init__()
        self.kind = kind
        self.f = {}
        lay = QFormLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        add = lambda key, label, w: (lay.addRow(label, w), self.f.__setitem__(key, w))
        line = lambda ph="": self._line(ph)
        if kind == "text":
            w = QPlainTextEdit()
            w.setPlaceholderText("Any text...")
            w.setMaximumHeight(110)
            w.textChanged.connect(self.changed)
            add("text", "Text", w)
        elif kind == "url":
            add("url", "Web address", line("example.com/my-page"))
        elif kind == "wifi":
            add("ssid", "Network name", line())
            pw = line()
            add("password", "Password", pw)
            sec = QComboBox()
            sec.addItem("WPA / WPA2 / WPA3", "WPA")
            sec.addItem("WEP (old)", "WEP")
            sec.addItem("No password", "nopass")
            sec.currentIndexChanged.connect(self.changed)
            add("security", "Security", sec)
            hid = QCheckBox("Hidden network")
            hid.toggled.connect(self.changed)
            add("hidden", "", hid)
        elif kind == "contact":
            for k, lab in (("name", "Full name"), ("org", "Company"), ("title", "Job title"), ("phone", "Phone"), ("mobile", "Mobile"),
                           ("email", "Email"), ("website", "Website"), ("address", "Address"), ("note", "Note")):
                add(k, lab, line())
        elif kind == "email":
            add("to", "To", line("name@example.com"))
            add("subject", "Subject", line())
            b = QPlainTextEdit()
            b.setMaximumHeight(80)
            b.textChanged.connect(self.changed)
            add("body", "Message", b)
        elif kind == "sms":
            add("number", "Phone number", line("+1 555 0100"))
            m = QPlainTextEdit()
            m.setMaximumHeight(80)
            m.textChanged.connect(self.changed)
            add("message", "Message", m)
        elif kind == "phone":
            add("number", "Phone number", line("+1 555 0100"))
        elif kind == "location":
            add("lat", "Latitude", line("48.8584"))
            add("lon", "Longitude", line("2.2945"))
        elif kind == "event":
            add("title", "Title", line())
            now = QDateTime.currentDateTime()
            s = QDateTimeEdit(now.addDays(1))
            e = QDateTimeEdit(now.addDays(1).addSecs(3600))
            for w in (s, e):
                w.setCalendarPopup(True)
                w.setDisplayFormat("yyyy-MM-dd  HH:mm")
                w.dateTimeChanged.connect(self.changed)
            add("start", "Starts", s)
            add("end", "Ends", e)
            add("place", "Place", line())
            add("description", "Details", line())
            ad = QCheckBox("All day")
            ad.toggled.connect(self.changed)
            add("all_day", "", ad)

    def _line(self, ph=""):
        w = QLineEdit()
        w.setPlaceholderText(ph)
        w.textChanged.connect(self.changed)
        return w

    def v(self, k):
        w = self.f[k]
        if isinstance(w, QPlainTextEdit):
            return w.toPlainText()
        if isinstance(w, QLineEdit):
            return w.text()
        if isinstance(w, QComboBox):
            return w.currentData()
        if isinstance(w, QCheckBox):
            return w.isChecked()
        if isinstance(w, QDateTimeEdit):
            return w.dateTime().toPython()
        return ""

    def text(self):
        k, v = self.kind, self.v
        if k == "text":
            return v("text")
        if k == "url":
            return payloads.url(v("url"))
        if k == "wifi":
            return payloads.wifi(v("ssid"), v("password"), v("security"), v("hidden"))
        if k == "contact":
            return payloads.contact(**{x: v(x) for x in ("name", "org", "title", "phone", "mobile", "email", "website", "address", "note")})
        if k == "email":
            return payloads.email(v("to"), v("subject"), v("body"))
        if k == "sms":
            return payloads.sms(v("number"), v("message"))
        if k == "phone":
            return payloads.phone(v("number"))
        if k == "location":
            return payloads.location(v("lat"), v("lon"))
        if k == "event":
            return payloads.event(v("title"), v("start"), v("end"), v("place"), v("description"), v("all_day"))
        return ""

    def set_text(self, t):
        """Put a plain text or address into this form (used by 'Use this text')."""
        if self.kind == "text":
            self.f["text"].setPlainText(t)
        elif self.kind == "url":
            self.f["url"].setText(t)


# ---------------------------------------------------------------- background work
class CheckWorker(QThread):
    done = Signal(int, bool)

    def __init__(self, serial, text, style):
        super().__init__()
        self.serial, self.text, self.style = serial, text, style

    def run(self):
        try:
            self.done.emit(self.serial, reader.scan_check(self.text, self.style))
        except Exception:
            self.done.emit(self.serial, False)


class BatchWorker(QThread):
    progress = Signal(int, int)
    finished_ok = Signal(object, object)

    def __init__(self, items, style, folder, fmt, size):
        super().__init__()
        self.items, self.style, self.folder, self.fmt, self.size = items, style, folder, fmt, size
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        saved, failed = batch.make_all(self.items, self.style, self.folder, self.fmt, self.size,
                                       progress=lambda a, b: self.progress.emit(a, b), cancelled=lambda: self._cancel)
        self.finished_ok.emit(saved, failed)


class ReadDialog(QDialog):
    use_text = Signal(str)

    def __init__(self, parent, results):
        super().__init__(parent)
        self.setWindowTitle("What the QR codes say")
        self.resize(560, 360)
        v = QVBoxLayout(self)
        self.box = QPlainTextEdit()
        self.box.setReadOnly(True)
        lines = []
        for src, text in results:
            lines.append(f"{os.path.basename(src)}  -  {payloads.describe(text)[1]}\n{text}\n")
        self.box.setPlainText("\n".join(lines))
        v.addWidget(self.box)
        self.texts = [t for _s, t in results]
        h = QHBoxLayout()
        cp = QPushButton("Copy text")
        cp.clicked.connect(lambda: QGuiApplication.clipboard().setText("\n".join(self.texts)))
        h.addWidget(cp)
        if len(self.texts) == 1 and payloads.describe(self.texts[0])[0] == "url":
            op = QPushButton("Open the link")
            op.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(self.texts[0])))
            h.addWidget(op)
        if len(self.texts) == 1:
            us = QPushButton("Make a new code from this")
            us.clicked.connect(lambda: (self.use_text.emit(self.texts[0]), self.accept()))
            h.addWidget(us)
        h.addStretch()
        ok = QPushButton("Close")
        ok.clicked.connect(self.accept)
        h.addWidget(ok)
        v.addLayout(h)


# ---------------------------------------------------------------- the window
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"QR Studio {__version__}")
        self.resize(1180, 780)
        self.settings = QSettings(ORG, ORG)
        self.logo_path = None
        self.serial = 0
        self.check_thread = None
        self.batch_thread = None
        self._built = False

        root = QWidget()
        self.setCentralWidget(root)
        outer = QHBoxLayout(root)

        # ---------- left: content + design
        panel = QWidget()
        left = QVBoxLayout(panel)
        left.setContentsMargins(0, 0, 6, 0)
        left.addWidget(QLabel("<b>1. What should the code say?</b>"))
        self.kind = QComboBox()
        for k in payloads.TYPES:
            self.kind.addItem(payloads.LABELS[k], k)
        left.addWidget(self.kind)
        self.stack = QStackedWidget()
        self.forms = {}
        for k in payloads.TYPES:
            f = Form(k)
            f.changed.connect(self.changed)
            self.forms[k] = f
            self.stack.addWidget(f)
        self.kind.currentIndexChanged.connect(self.show_form)
        left.addWidget(self.stack)

        left.addWidget(QLabel("<b>2. Design</b>"))
        box = QGroupBox()
        form = QFormLayout(box)
        self.preset = QComboBox()
        self.preset.addItem("Quick styles...")
        for n in PRESETS:
            self.preset.addItem(n)
        self.preset.activated.connect(self.apply_preset)
        form.addRow("Style", self.preset)
        self.fg = ColorPick((0, 0, 0))
        self.bg = ColorPick((255, 255, 255))
        self.transparent = QCheckBox("Transparent background")
        self.grad_on = QCheckBox("Fade to a second colour")
        self.grad = ColorPick((20, 30, 120))
        self.grad_dir = QComboBox()
        for k, t in (("diagonal", "Diagonal"), ("horizontal", "Left to right"), ("vertical", "Top to bottom")):
            self.grad_dir.addItem(t, k)
        self.eye_on = QCheckBox("Own colour for corner marks")
        self.eye_col = ColorPick((150, 0, 0))
        form.addRow("Code colour", self.fg)
        form.addRow("Background", self.bg)
        form.addRow("", self.transparent)
        form.addRow("", self.grad_on)
        form.addRow("Second colour", self.grad)
        form.addRow("Direction", self.grad_dir)
        form.addRow("", self.eye_on)
        form.addRow("Corner colour", self.eye_col)
        self.body = QComboBox()
        for k in render.BODY_SHAPES:
            self.body.addItem(render.BODY_LABELS[k], k)
        self.eye = QComboBox()
        for k in render.EYE_SHAPES:
            self.eye.addItem(render.EYE_LABELS[k], k)
        form.addRow("Dot shape", self.body)
        form.addRow("Corner marks", self.eye)
        self.border = QSpinBox()
        self.border.setRange(0, 12)
        self.border.setValue(4)
        self.border.setSuffix(" squares")
        form.addRow("Empty margin", self.border)
        self.error = QComboBox()
        for k, t in render.ERROR_LABELS.items():
            self.error.addItem(t, k)
        self.error.setToolTip("How much of the code can be damaged or covered and still scan. Higher = a denser code.")
        form.addRow("Error correction", self.error)
        left.addWidget(box)

        left.addWidget(QLabel("<b>3. Logo (optional)</b>"))
        lb = QGroupBox()
        lf = QFormLayout(lb)
        row = QHBoxLayout()
        self.logo_btn = QPushButton("Choose a picture...")
        self.logo_btn.clicked.connect(self.choose_logo)
        self.logo_clear = QPushButton("Remove")
        self.logo_clear.clicked.connect(self.clear_logo)
        row.addWidget(self.logo_btn, 1)
        row.addWidget(self.logo_clear)
        lf.addRow(row)
        self.logo_size = QSlider(Qt.Horizontal)
        self.logo_size.setRange(8, 35)
        self.logo_size.setValue(22)
        self.logo_size.setToolTip("Share of the code's width. Smaller scans more reliably.")
        lf.addRow("Logo size", self.logo_size)
        self.logo_pad = QCheckBox("Clear patch behind the logo")
        self.logo_pad.setChecked(True)
        lf.addRow("", self.logo_pad)
        left.addWidget(lb)
        left.addStretch()

        scroll = QScrollArea()
        scroll.setWidget(panel)
        scroll.setWidgetResizable(True)
        scroll.setFixedWidth(400)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QScrollArea.NoFrame)
        outer.addWidget(scroll)

        # ---------- right: preview + actions
        right = QVBoxLayout()
        outer.addLayout(right, 1)
        self.preview = Preview()
        right.addWidget(self.preview, 1)
        self.check_label = QLabel("")
        self.check_label.setWordWrap(True)
        right.addWidget(self.check_label)
        self.warn_label = QLabel("")
        self.warn_label.setWordWrap(True)
        self.warn_label.setStyleSheet("color: #c27c00;")
        right.addWidget(self.warn_label)
        row = QHBoxLayout()
        self.size = QSpinBox()
        self.size.setRange(100, 4000)
        self.size.setValue(1024)
        self.size.setSingleStep(100)
        self.size.setSuffix(" px")
        row.addWidget(QLabel("Picture size"))
        row.addWidget(self.size)
        self.save_btn = QPushButton("Save...")
        self.save_btn.clicked.connect(self.save)
        f = self.save_btn.font()
        f.setBold(True)
        self.save_btn.setFont(f)
        self.copy_btn = QPushButton("Copy picture")
        self.copy_btn.clicked.connect(self.copy)
        self.read_btn = QPushButton("Read a code...")
        self.read_btn.setToolTip("Find and read the QR code in a picture (or on the clipboard)")
        self.read_btn.clicked.connect(self.read_pictures)
        self.batch_btn = QPushButton("Many from a list...")
        self.batch_btn.clicked.connect(self.run_batch)
        for b in (self.save_btn, self.copy_btn):
            row.addWidget(b)
        row.addStretch()
        row.addWidget(self.read_btn)
        row.addWidget(self.batch_btn)
        right.addLayout(row)

        self.status = QLabel("Ready.")
        self.statusBar().addWidget(self.status, 1)

        fm = self.menuBar().addMenu("&File")
        for text, key, fn in (("Save...", QKeySequence.Save, self.save), ("Copy picture", QKeySequence.Copy, self.copy),
                              ("Read a code from a picture...", None, self.read_pictures), ("Make many from a list...", None, self.run_batch),
                              ("Quit", QKeySequence.Quit, self.close)):
            a = QAction(text, self)
            if key:
                a.setShortcut(key)
            a.triggered.connect(fn)
            fm.addAction(a)
        theme.add_menu(self, self.settings)
        hm = self.menuBar().addMenu("&Help")
        for text, fn in (("Tips for codes that scan well", self.tips), ("About", self.about)):
            a = QAction(text, self)
            a.triggered.connect(fn)
            hm.addAction(a)

        for w in (self.fg, self.bg, self.grad, self.eye_col):
            w.changed.connect(self.changed)
        for w in (self.transparent, self.grad_on, self.eye_on, self.logo_pad):
            w.toggled.connect(self.changed)
        for w in (self.grad_dir, self.body, self.eye, self.error):
            w.currentIndexChanged.connect(self.changed)
        self.border.valueChanged.connect(self.changed)
        self.logo_size.valueChanged.connect(self.changed)

        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(120)
        self.timer.timeout.connect(self.refresh)
        self.check_timer = QTimer(self)
        self.check_timer.setSingleShot(True)
        self.check_timer.setInterval(500)
        self.check_timer.timeout.connect(self.start_check)

        self.show_form(0)
        self.load_settings()
        self._built = True
        self.update_enabled()
        self.refresh()

    def show_form(self, i):
        self.stack.setCurrentIndex(i)
        for j in range(self.stack.count()):                 # only the shown form decides the height (no empty gap)
            pg = self.stack.widget(j)
            pg.setSizePolicy(pg.sizePolicy().horizontalPolicy(), QSizePolicy.Preferred if j == i else QSizePolicy.Ignored)
        self.stack.adjustSize()
        self.changed()

    # ---------- settings <-> widgets
    def style(self):
        return render.Style(
            fg=self.fg.rgb, bg=self.bg.rgb, transparent=self.transparent.isChecked(),
            gradient=self.grad.rgb if self.grad_on.isChecked() else None, gradient_dir=self.grad_dir.currentData(),
            body=self.body.currentData(), eye=self.eye.currentData(), eye_color=self.eye_col.rgb if self.eye_on.isChecked() else None,
            border=self.border.value(), error=self.error.currentData(), logo=self.logo_path if self.logo_path and os.path.exists(self.logo_path) else None,
            logo_scale=self.logo_size.value() / 100.0, logo_pad=self.logo_pad.isChecked())

    def set_style(self, s):
        self._built, was = False, self._built
        self.fg.set(s.fg)
        self.bg.set(s.bg)
        self.transparent.setChecked(s.transparent)
        self.grad_on.setChecked(s.gradient is not None)
        if s.gradient:
            self.grad.set(s.gradient)
        self.grad_dir.setCurrentIndex(max(0, self.grad_dir.findData(s.gradient_dir)))
        self.body.setCurrentIndex(max(0, self.body.findData(s.body)))
        self.eye.setCurrentIndex(max(0, self.eye.findData(s.eye)))
        self.eye_on.setChecked(s.eye_color is not None)
        if s.eye_color:
            self.eye_col.set(s.eye_color)
        self.border.setValue(s.border)
        self.error.setCurrentIndex(max(0, self.error.findData(s.error)))
        self.logo_size.setValue(int(round(s.logo_scale * 100)))
        self.logo_pad.setChecked(s.logo_pad)
        self._built = was
        self.update_enabled()

    def apply_preset(self, i):
        if i <= 0:
            return
        base = render.Style(**PRESETS[self.preset.itemText(i)])
        base.logo, base.logo_scale, base.logo_pad = None, self.logo_size.value() / 100.0, self.logo_pad.isChecked()
        self.set_style(base)
        self.preset.setCurrentIndex(0)
        self.changed()

    def load_settings(self):
        try:
            d = json.loads(self.settings.value("design", "{}"))
            s = render.Style()
            for k, v in d.items():
                if hasattr(s, k):
                    setattr(s, k, tuple(v) if isinstance(v, list) else v)
            self.logo_path = s.logo if s.logo and os.path.exists(s.logo) else None
            self.set_style(s)
        except Exception:
            pass
        self.size.setValue(int(self.settings.value("size", 1024)))
        if self.logo_path:
            self.logo_btn.setText(os.path.basename(self.logo_path))

    def save_settings(self):
        d = asdict(self.style())
        d["logo"] = self.logo_path
        self.settings.setValue("design", json.dumps(d))
        self.settings.setValue("size", self.size.value())

    def update_enabled(self):
        self.grad.setEnabled(self.grad_on.isChecked())
        self.grad_dir.setEnabled(self.grad_on.isChecked())
        self.eye_col.setEnabled(self.eye_on.isChecked())
        self.bg.setEnabled(not self.transparent.isChecked())
        has = bool(self.logo_path)
        self.logo_size.setEnabled(has)
        self.logo_pad.setEnabled(has)
        self.logo_clear.setEnabled(has)

    # ---------- the picture
    def content(self):
        return self.forms[self.kind.currentData()].text()

    def changed(self, *_):
        if not self._built:
            return
        self.update_enabled()
        self.timer.start()

    def refresh(self):
        text, st = self.content(), self.style()
        self.serial += 1
        self.check_label.setText("")
        has = bool(text)
        for b in (self.save_btn, self.copy_btn):
            b.setEnabled(has)
        if not has:
            self.preview.message = "Fill in the details on the left to make a code."
            self.preview.set_image(None)
            self.warn_label.setText("")
            return
        try:
            im = render.render_png(text, st, PREVIEW)
        except ValueError as e:
            self.preview.message = str(e)
            self.preview.set_image(None)
            self.warn_label.setText("")
            for b in (self.save_btn, self.copy_btn):
                b.setEnabled(False)
            return
        self.preview.set_image(im)
        w = render.warnings(st)
        self.warn_label.setText("\n".join("• " + x for x in w))
        self.check_label.setText("Checking that it scans...")
        self.check_timer.start()

    def start_check(self):
        text, st = self.content(), self.style()
        if not self._built:
            return
        if not text or self.check_thread is not None:
            if self.check_thread is not None:
                self.check_timer.start()                  # wait for the running check, then run again
            return
        self.check_thread = CheckWorker(self.serial, text, st)
        self.check_thread.done.connect(self.on_check)
        self.check_thread.finished.connect(self.on_check_finished)
        self.check_thread.start()

    def on_check(self, serial, ok):
        if serial != self.serial:
            return                                         # the design has changed since
        if ok:
            self.check_label.setText("✓ The test reader can read this code. (Still try it with your phone before printing.)")
        else:
            self.check_label.setText("✗ The test reader could NOT read this code. Try darker colours, simpler shapes or a smaller logo.")

    def on_check_finished(self):
        t, self.check_thread = self.check_thread, None
        if t:
            t.wait()                                         # make sure it has really stopped before letting go of it
            t.deleteLater()

    # ---------- logo
    def choose_logo(self):
        pattern = "Pictures (*.png *.jpg *.jpeg *.webp *.bmp *.gif *.tif *.tiff)"
        p, _ = QFileDialog.getOpenFileName(self, "Logo picture", self.settings.value("last_dir", os.path.expanduser("~")), pattern)
        if p:
            self.settings.setValue("last_dir", os.path.dirname(p))
            try:
                from PIL import Image
                with Image.open(p) as im:
                    im.verify()
            except Exception:
                QMessageBox.warning(self, "Logo", "That file could not be opened as a picture.")
                return
            self.logo_path = p
            self.logo_btn.setText(os.path.basename(p))
            if self.error.currentData() in ("L", "M"):
                self.error.setCurrentIndex(self.error.findData("auto"))
            self.changed()

    def clear_logo(self):
        self.logo_path = None
        self.logo_btn.setText("Choose a picture...")
        self.changed()

    # ---------- saving and copying
    def save(self):
        text, st = self.content(), self.style()
        if not text:
            return
        filt = ";;".join(f"{t} (*.{k})" for k, t in render.FORMATS.items())
        start = os.path.join(self.settings.value("save_dir", os.path.expanduser("~")), "qr_code.png")
        path, chosen = QFileDialog.getSaveFileName(self, "Save the QR code", start, filt)
        if not path:
            return
        if not os.path.splitext(path)[1]:
            ext = chosen.split("(*.")[-1].rstrip(")") if "(*." in chosen else "png"
            path += "." + ext
        try:
            render.save(text, st, path, self.size.value())
        except Exception as e:
            QMessageBox.warning(self, "Could not save", str(e))
            return
        self.settings.setValue("save_dir", os.path.dirname(path))
        self.status.setText(f"Saved {path}")

    def copy(self):
        text = self.content()
        if not text:
            return
        im = render.render_png(text, self.style(), self.size.value())
        QGuiApplication.clipboard().setImage(pil_to_qimage(im))
        self.status.setText("Picture copied. Paste it into a document or message.")

    # ---------- reading
    def read_pictures(self):
        pattern = "Pictures (*.png *.jpg *.jpeg *.webp *.bmp *.gif *.tif *.tiff);;All files (*)"
        files, _ = QFileDialog.getOpenFileNames(self, "Pictures with QR codes", self.settings.value("last_dir", os.path.expanduser("~")), pattern)
        results, missed = [], []
        if files:
            self.settings.setValue("last_dir", os.path.dirname(files[0]))
        for f in files:
            try:
                found = reader.read_file(f)
            except Exception:
                found = []
            (results.extend([(f, t) for t in found]) if found else missed.append(os.path.basename(f)))
        if not files:
            img = QGuiApplication.clipboard().image()
            if not img.isNull():
                from PIL import Image
                import io
                from PySide6.QtCore import QBuffer, QIODevice
                buf = QBuffer()
                buf.open(QIODevice.WriteOnly)
                img.save(buf, "PNG")
                found = reader.read(Image.open(io.BytesIO(bytes(buf.data()))))
                results.extend([("clipboard", t) for t in found])
                if not found:
                    missed.append("the clipboard picture")
            else:
                return
        if results:
            d = ReadDialog(self, results)
            d.use_text.connect(self.use_text)
            d.exec()
        if missed:
            QMessageBox.information(self, "No code found", "No QR code was found in: " + ", ".join(missed) +
                                    "\n\nTip: crop the picture closer to the code, or use a sharper picture.")

    def use_text(self, t):
        k = "url" if payloads.describe(t)[0] == "url" else "text"
        self.kind.setCurrentIndex(self.kind.findData(k))
        self.forms[k].set_text(t)

    # ---------- batch
    def run_batch(self):
        if self.batch_thread:
            return
        lst, _ = QFileDialog.getOpenFileName(self, "A list: .txt (one per line) or .csv (content, file name)",
                                             self.settings.value("last_dir", os.path.expanduser("~")), "Lists (*.txt *.csv)")
        if not lst:
            return
        try:
            items = batch.read_list(lst)
        except Exception as e:
            QMessageBox.warning(self, "List", f"Could not read the list: {e}")
            return
        if not items:
            QMessageBox.information(self, "List", "The list is empty.")
            return
        folder = QFileDialog.getExistingDirectory(self, "Where should the codes go?", os.path.dirname(lst))
        if not folder:
            return
        fmts = list(render.FORMATS)
        from PySide6.QtWidgets import QInputDialog
        fmt, ok = QInputDialog.getItem(self, "Format", f"Make {len(items)} code(s) as:", [render.FORMATS[k] for k in fmts], 0, False)
        if not ok:
            return
        fmt = fmts[[render.FORMATS[k] for k in fmts].index(fmt)]
        dlg = QProgressDialog("Making codes...", "Stop", 0, len(items), self)
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(0)
        w = BatchWorker(items, self.style(), folder, fmt, self.size.value())
        self.batch_thread = w
        w.progress.connect(lambda a, b: dlg.setValue(a))
        dlg.canceled.connect(w.cancel)
        w.finished_ok.connect(lambda saved, failed: self.batch_done(saved, failed, folder, dlg))
        w.start()

    def batch_done(self, saved, failed, folder, dlg):
        dlg.close()
        t, self.batch_thread = self.batch_thread, None
        if t:
            t.wait()
            t.deleteLater()
        msg = f"Made {len(saved)} code(s) in:\n{folder}"
        if failed:
            msg += f"\n\n{len(failed)} could not be made:\n" + "\n".join(f"• {c[:40]}: {e}" for c, e in failed[:8])
        self.status.setText(f"Made {len(saved)} code(s).")
        QMessageBox.information(self, "Done", msg)

    # ---------- help
    def tips(self):
        QMessageBox.information(self, "Tips for codes that scan well", (
            "• Dark code on a light background is safest. Light-on-dark codes fail on many scanners.\n"
            "• Keep strong contrast: aim for 4:1 or more (the warnings tell you).\n"
            "• Keep the empty margin (4 squares) so the code stands out from what is around it.\n"
            "• A logo covers part of the code: keep it small (20-25%) and use error correction 'High'.\n"
            "• Shorter text makes a simpler, easier code. A short web address works best.\n"
            "• Print at least 2 cm (about 0.8 in) wide; more if people scan from far away.\n"
            "• Always test the final printed or on-screen code with a phone."))

    def about(self):
        QMessageBox.about(self, "About QR Studio", f"QR Studio {__version__}\nMakes and reads QR codes on your computer.\n"
                          "Nothing is uploaded: no internet is needed.\nQR encoding by Segno (BSD).")

    def closeEvent(self, e):
        self._built = False
        self.timer.stop()
        self.check_timer.stop()
        for t in (self.check_thread, self.batch_thread):
            if t:
                t.wait(5000)
        self.save_settings()
        super().closeEvent(e)


def run():
    app = QApplication(sys.argv)
    app.setApplicationName("QR Studio")
    theme.init(QSettings(ORG, ORG))
    w = MainWindow()
    w.show()
    return app.exec()
