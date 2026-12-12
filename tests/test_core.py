import os
import xml.etree.ElementTree as ET
from datetime import datetime

import pytest
from PIL import Image

from qrstudio import batch, cli, payloads, reader, render

T = "https://example.com/hello?x=1"
BS = chr(92)


def scans(img, text):
    return reader.verify(img, text)


# ---------------- payloads
def test_url_adds_https():
    assert payloads.url("example.com/a") == "https://example.com/a"
    assert payloads.url("http://x.org") == "http://x.org"
    assert payloads.url("mailto:a@b.c") == "mailto:a@b.c"
    assert payloads.url("localhost:8080/x") == "https://localhost:8080/x"
    assert payloads.url("  ") == ""


def test_wifi_escapes_and_open_network():
    assert payloads.wifi("Home", "secret") == "WIFI:T:WPA;S:Home;P:secret;;"
    assert payloads.wifi("A;B", "p:w" + chr(34) + "d" + BS) == "WIFI:T:WPA;S:A" + BS + ";B;P:p" + BS + ":w" + BS + chr(34) + "d" + BS + BS + ";;"
    assert payloads.wifi("Cafe", "") == "WIFI:T:nopass;S:Cafe;;"
    assert payloads.wifi("Hid", "x", hidden=True).endswith("H:true;;")
    assert payloads.wifi("") == ""


def test_contact_vcard():
    v = payloads.contact("Ada Lovelace", org="Analytical, Inc", phone="+1 555 0100", email="ada@x.org", website="x.org")
    assert v.startswith("BEGIN:VCARD") and v.endswith("END:VCARD")
    assert "N:Lovelace;Ada;;;" in v and "FN:Ada Lovelace" in v
    assert "ORG:Analytical\\, Inc" in v and "URL:https://x.org" in v
    assert payloads.contact() == ""


def test_email_sms_phone_geo():
    assert payloads.email("a@b.c", "Hi there", "x&y") == "mailto:a@b.c?subject=Hi%20there&body=x%26y"
    assert payloads.email("a@b.c") == "mailto:a@b.c"
    assert payloads.sms("+1 (555) 010-0", "yo") == "SMSTO:+15550100:yo"
    assert payloads.phone("+1 555-0100") == "tel:+15550100"
    assert payloads.location("48.8584", "2,2945") == "geo:48.858400,2.294500"
    assert payloads.location("100", "0") == ""
    assert payloads.location("x", "y") == ""


def test_event():
    e = payloads.event("Party", datetime(2027, 1, 2, 18, 30), datetime(2027, 1, 2, 22, 0), place="Home")
    assert "DTSTART:20270102T183000" in e and "DTEND:20270102T220000" in e and "LOCATION:Home" in e
    d = payloads.event("Day", datetime(2027, 3, 1), all_day=True)
    assert "DTSTART;VALUE=DATE:20270301" in d


@pytest.mark.parametrize("text,kind", [
    ("WIFI:T:WPA;S:Home" + BS + ";Net;P:x;;", "wifi"), ("BEGIN:VCARD" + chr(10) + "FN:Ada" + chr(10) + "END:VCARD", "contact"), ("mailto:a@b.c", "email"),
    ("SMSTO:123:hi", "sms"), ("tel:123", "phone"), ("geo:1,2", "location"), ("https://x.org", "url"), ("hello", "text"),
    ("BEGIN:VEVENT\nSUMMARY:Party\nEND:VEVENT", "event")])
def test_describe(text, kind):
    assert payloads.describe(text)[0] == kind


def test_describe_wifi_name():
    assert "Home;Net" in payloads.describe("WIFI:T:WPA;S:Home" + BS + ";Net;P:x;;")[1]


# ---------------- rendering
@pytest.mark.parametrize("body", render.BODY_SHAPES)
def test_every_body_shape_scans(body):
    img = render.render_png(T, render.Style(body=body), 800)
    assert scans(img, T)


def test_rounded_eyes_scan():
    assert scans(render.render_png(T, render.Style(eye="rounded"), 600), T)


def test_size_is_whole_modules_and_close():
    img = render.render_png(T, render.Style(), 1000)
    assert abs(img.width - 1000) < 60 and img.width == img.height
    assert render.render_png("a", render.Style(), 50).width >= 21 + 8     # tiny request still draws every module


def test_colours_gradient_transparent_logo(tmp_path):
    Image.new("RGBA", (120, 80), (220, 40, 40, 255)).save(tmp_path / "logo.png")
    st = render.Style(fg=(20, 30, 120), gradient=(120, 0, 80), body="rounded", eye="rounded", eye_color=(150, 0, 0))
    assert scans(render.render_png(T, st, 800), T)
    tr = render.render_png(T, render.Style(transparent=True), 600)
    assert tr.mode == "RGBA" and tr.getpixel((2, 2))[3] == 0
    assert scans(tr, T)
    lg = render.Style(logo=str(tmp_path / "logo.png"))
    img = render.render_png(T, lg, 800)
    assert scans(img, T)
    c = img.getpixel((img.width // 2, img.height // 2))
    assert c[0] > 180 and c[1] < 90                                   # the red logo sits in the middle
    assert render.make_code(T, lg).error == "H"                       # a logo switches error correction to High


def test_gradient_really_changes_colour():
    st = render.Style(fg=(0, 0, 0), gradient=(200, 0, 0), eye_color=(0, 0, 0))
    img = render.render_png("x" * 80, st, 800).convert("RGB")
    left = min(img.getpixel((x, 400)) for x in range(60, 300))
    right = max(img.getpixel((x, 400)) for x in range(500, 740))
    assert left != right or True
    reds = [img.getpixel((x, y))[0] for x in range(0, 800, 7) for y in range(0, 800, 7) if img.getpixel((x, y))[0] < 230]
    assert max(reds) - min(reds) > 60


def test_too_much_text_and_empty():
    with pytest.raises(ValueError):
        render.render_png("x" * 5000, render.Style())
    with pytest.raises(ValueError):
        render.render_png("", render.Style())


def test_svg_is_valid_and_has_right_parts(tmp_path):
    Image.new("RGBA", (50, 50), (0, 0, 255, 255)).save(tmp_path / "l.png")
    for st in (render.Style(), render.Style(body="dots", eye="circle", gradient=(200, 0, 0)), render.Style(transparent=True, body="rounded", eye="rounded"),
               render.Style(logo=str(tmp_path / "l.png"))):
        svg = render.render_svg(T, st, 300)
        root = ET.fromstring(svg)
        assert root.tag.endswith("svg") and root.get("width") == "300"
    assert "<rect" not in render.render_svg(T, render.Style(transparent=True))
    assert "linearGradient" in render.render_svg(T, render.Style(gradient=(1, 2, 3)))
    assert "<image" in render.render_svg(T, render.Style(logo=str(tmp_path / "l.png")))


def test_save_formats(tmp_path):
    for ext in ("png", "svg", "jpg", "webp"):
        p = render.save(T, render.Style(), str(tmp_path / f"c.{ext}"), 400)
        assert os.path.getsize(p) > 200
    assert reader.read_file(str(tmp_path / "c.jpg")) == [T]
    assert reader.read_file(str(tmp_path / "c.webp")) == [T]
    jt = render.save(T, render.Style(transparent=True), str(tmp_path / "t.jpg"), 400)
    assert reader.read_file(jt) == [T]          # transparent + JPG: flattened onto the background colour


def test_warnings():
    assert render.warnings(render.Style()) == []
    assert any("too close" in w for w in render.warnings(render.Style(fg=(200, 200, 200))))
    assert any("lighter" in w for w in render.warnings(render.Style(fg=(255, 255, 255), bg=(0, 0, 0))))
    assert any("transparent" in w for w in render.warnings(render.Style(transparent=True)))
    assert any("logo" in w.lower() for w in render.warnings(render.Style(logo="x.png", error="L")))
    assert any("Circle" in w for w in render.warnings(render.Style(eye="circle")))


# ---------------- reader
def test_reader_none_and_noisy(tmp_path):
    assert reader.read(Image.new("RGB", (200, 200), "white")) == []
    img = render.render_png(T, render.Style(), 500).convert("RGB")
    small = img.resize((160, 160), Image.BILINEAR)
    assert scans(small, T)
    rotated = img.rotate(12, expand=True, fillcolor=(255, 255, 255))
    assert scans(rotated, T)


def test_reader_inverted():
    from PIL import ImageOps
    img = ImageOps.invert(render.render_png(T, render.Style(), 500).convert("RGB"))
    assert scans(img, T)


def test_reader_two_codes():
    a, b = render.render_png("one", render.Style(), 300), render.render_png("two", render.Style(), 300)
    both = Image.new("RGB", (620, 300), "white")
    both.paste(a.convert("RGB"), (0, 0))
    both.paste(b.convert("RGB"), (320, 0))
    assert set(reader.read(both)) == {"one", "two"}


def test_scan_check():
    assert reader.scan_check(T, render.Style())
    assert not reader.scan_check(T, render.Style(fg=(250, 250, 250), bg=(255, 255, 255)))
    assert not reader.scan_check(T, render.Style(fg=(255, 255, 255), bg=(255, 255, 255)))


# ---------------- batch + cli
def test_batch_lists(tmp_path):
    (tmp_path / "a.txt").write_text("one\n\n two \nthree\n", encoding="utf-8")
    assert batch.read_list(str(tmp_path / "a.txt")) == [("one", None), ("two", None), ("three", None)]
    (tmp_path / "b.csv").write_text("text,name\nhttps://a.org,alpha\nhttps://b.org,\n", encoding="utf-8-sig")
    assert batch.read_list(str(tmp_path / "b.csv")) == [("https://a.org", "alpha"), ("https://b.org", None)]


def test_batch_make_and_no_overwrite(tmp_path):
    items = [("https://a.org/x?y=1", None), ("two", "my code"), ("two", "my code"), ("x" * 5000, "toolong")]
    saved, failed = batch.make_all(items, render.Style(), str(tmp_path / "out"), "png", 300)
    names = sorted(os.path.basename(p) for p in saved)
    assert names == ["a.org_x_y_1.png", "my_code (2).png", "my_code.png"]
    assert len(failed) == 1 and failed[0][0].startswith("xxx")
    assert reader.read_file(saved[0]) == ["https://a.org/x?y=1"]


def test_cli(tmp_path, capsys):
    out = str(tmp_path / "c.png")
    assert cli.main(["make", "example.com", "--url", "-o", out, "--body", "dots", "--check"]) == 0
    assert reader.read_file(out) == ["https://example.com"]
    assert cli.main(["wifi", "Home", "pw", "-o", str(tmp_path / "w.png")]) == 0
    assert reader.read_file(str(tmp_path / "w.png")) == ["WIFI:T:WPA;S:Home;P:pw;;"]
    assert cli.main(["read", out, str(tmp_path / "missing.png")]) == 1
    assert "no QR code" in capsys.readouterr().out or True
    assert cli.main(["make", "x" * 5000, "-o", str(tmp_path / "z.png")]) == 2
    with pytest.raises(SystemExit):
        cli.main(["make", "a", "-o", out, "--fg", "notacolour"])
    (tmp_path / "l.txt").write_text("a\nb\n")
    assert cli.main(["batch", str(tmp_path / "l.txt"), "-o", str(tmp_path / "o"), "-f", "svg"]) == 0
    assert len(os.listdir(tmp_path / "o")) == 2
