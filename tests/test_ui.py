import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PIL import Image
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QInputDialog, QMessageBox

from qrstudio import reader, render, theme, ui


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def win(app, tmp_path):
    QSettings(ui.ORG, ui.ORG).clear()
    theme.init(QSettings(ui.ORG, ui.ORG))
    w = ui.MainWindow()
    w.show()
    yield w
    w.close()
    QSettings(ui.ORG, ui.ORG).clear()


def wait(app, cond, timeout=30):
    t = time.time()
    while time.time() - t < timeout:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False


def type_url(win, app, text="example.com/page"):
    win.kind.setCurrentIndex(win.kind.findData("url"))
    win.forms["url"].f["url"].setText(text)
    assert wait(app, lambda: win.preview.pix is not None)


def test_starts_empty(win):
    assert win.content() == "" and not win.save_btn.isEnabled() and win.preview.pix is None


def test_url_makes_preview_and_check(win, app):
    type_url(win, app)
    assert win.content() == "https://example.com/page" and win.save_btn.isEnabled()
    assert wait(app, lambda: "✓" in win.check_label.text())


def test_bad_design_warns_and_fails_check(win, app):
    type_url(win, app)
    win.fg.set((240, 240, 240))
    win.changed()
    assert wait(app, lambda: "too close" in win.warn_label.text())
    assert wait(app, lambda: "✗" in win.check_label.text())


def test_too_long_text_is_explained(win, app):
    win.kind.setCurrentIndex(win.kind.findData("text"))
    win.forms["text"].f["text"].setPlainText("x" * 6000)
    assert wait(app, lambda: "too much" in win.preview.message.lower())
    assert not win.save_btn.isEnabled()


def test_every_form_makes_content(win, app):
    samples = {"wifi": {"ssid": "Home", "password": "pw"}, "contact": {"name": "Ada Lovelace", "email": "a@b.c"},
               "email": {"to": "a@b.c", "subject": "Hi"}, "sms": {"number": "123", "message": "yo"}, "phone": {"number": "555 0100"},
               "location": {"lat": "1", "lon": "2"}, "event": {"title": "Party"}, "text": {"text": "hello"}, "url": {"url": "x.org"}}
    for k, vals in samples.items():
        win.kind.setCurrentIndex(win.kind.findData(k))
        f = win.forms[k]
        for name, v in vals.items():
            w = f.f[name]
            (w.setPlainText if hasattr(w, "setPlainText") else w.setText)(v)
        t = win.content()
        assert t, k
        assert reader.verify(render.render_png(t, render.Style(), 500), t), k
    assert win.forms["wifi"].text() == "WIFI:T:WPA;S:Home;P:pw;;"


def test_preset_and_style_roundtrip(win, app):
    win.apply_preset(win.preset.findText("Forest dots"))
    st = win.style()
    assert st.body == "dots" and st.eye == "rounded" and st.eye_color == (10, 60, 30)
    win.apply_preset(win.preset.findText("Sunset gradient"))
    assert win.style().gradient == (20, 30, 120)


def test_logo_flow(win, app, tmp_path, monkeypatch):
    type_url(win, app)
    Image.new("RGBA", (100, 100), (200, 30, 30, 255)).save(tmp_path / "logo.png")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(tmp_path / "logo.png"), ""))
    win.choose_logo()
    assert win.style().logo and win.error.currentData() == "auto"
    assert render.make_code("x", win.style()).error == "H"
    win.clear_logo()
    assert win.style().logo is None


def test_save_copy_and_settings_remembered(win, app, tmp_path, monkeypatch):
    type_url(win, app)
    win.body.setCurrentIndex(win.body.findData("dots"))
    win.size.setValue(600)
    out = str(tmp_path / "q.svg")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (out, ""))
    win.save()
    assert os.path.getsize(out) > 500
    out2 = str(tmp_path / "q.png")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (out2, ""))
    win.save()
    assert reader.read_file(out2) == ["https://example.com/page"]
    win.copy()
    assert not QApplication.clipboard().image().isNull()
    win.close()
    w2 = ui.MainWindow()
    assert w2.style().body == "dots" and w2.size.value() == 600
    w2.close()


def test_read_dialog_and_use_text(win, app, tmp_path, monkeypatch):
    p = tmp_path / "r.png"
    render.render_png("https://read.me/x", render.Style(), 400).save(p)
    shown = {}
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *a, **k: ([str(p)], ""))
    monkeypatch.setattr(ui.ReadDialog, "exec", lambda self: shown.setdefault("text", self.box.toPlainText()) and self.use_text.emit(self.texts[0]) or 0)
    win.read_pictures()
    assert "https://read.me/x" in shown["text"] and "Web address" in shown["text"]
    assert win.kind.currentData() == "url" and win.content() == "https://read.me/x"
    blank = tmp_path / "blank.png"
    Image.new("RGB", (200, 200), "white").save(blank)
    seen = []
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *a, **k: ([str(blank)], ""))
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: seen.append(a[2]))
    win.read_pictures()
    assert "blank.png" in seen[0]


def test_batch_flow(win, app, tmp_path, monkeypatch):
    lst = tmp_path / "list.csv"
    lst.write_text("text,name\nhttps://a.org,alpha\nbeta\n", encoding="utf-8")
    out = tmp_path / "out"
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(lst), ""))
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a, **k: str(out))
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a, **k: (render.FORMATS["png"], True))
    done = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: done.append(a[2]))
    win.size.setValue(300)
    win.run_batch()
    assert wait(app, lambda: bool(done))
    assert sorted(os.listdir(out)) == ["alpha.png", "beta.png"]
    assert "Made 2" in done[0]


def test_dark_theme_and_window_survives(win, app):
    theme.apply("dark")
    app.processEvents()
    assert theme.is_dark()
    theme.apply("light")
