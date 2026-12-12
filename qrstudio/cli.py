"""Command line:
    python -m qrstudio make "https://example.com" -o code.png [--body dots] [--eye rounded] [--fg #000000] [--bg #ffffff]
                             [--gradient #ff0000] [--transparent] [--logo logo.png] [--size 1024] [--error auto|L|M|Q|H] [--check]
    python -m qrstudio wifi "Network" "password" -o wifi.png
    python -m qrstudio read picture.png [more pictures]
    python -m qrstudio batch list.csv -o FOLDER [-f png|svg|jpg|webp]
"""
import argparse
import sys

from . import batch, payloads, reader, render


def _rgb(s):
    s = s.strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) != 6:
        raise argparse.ArgumentTypeError(f"'{s}' is not a colour like #1a2b3c")
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


def _style_args(p):
    p.add_argument("--fg", type=_rgb, default=(0, 0, 0))
    p.add_argument("--bg", type=_rgb, default=(255, 255, 255))
    p.add_argument("--gradient", type=_rgb, default=None)
    p.add_argument("--transparent", action="store_true")
    p.add_argument("--body", choices=render.BODY_SHAPES, default="square")
    p.add_argument("--eye", choices=render.EYE_SHAPES, default="square")
    p.add_argument("--eye-color", type=_rgb, default=None)
    p.add_argument("--border", type=int, default=4)
    p.add_argument("--error", choices=["auto", "L", "M", "Q", "H"], default="auto")
    p.add_argument("--logo", default=None)
    p.add_argument("--size", type=int, default=1024)
    p.add_argument("--check", action="store_true", help="read the finished code back to check it scans")


def _style(a):
    return render.Style(fg=a.fg, bg=a.bg, gradient=a.gradient, transparent=a.transparent, body=a.body, eye=a.eye,
                        eye_color=a.eye_color, border=a.border, error=a.error, logo=a.logo)


def _make(text, a):
    st = _style(a)
    for w in render.warnings(st):
        print("Note:", w, file=sys.stderr)
    path = render.save(text, st, a.output, a.size)
    print("Saved", path)
    if a.check:
        ok = reader.scan_check(text, st)
        print("Scan check:", "the test reader can read it." if ok else "the test reader could NOT read it. Try a phone, or simplify the design.")
        return 0 if ok else 3
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="qrstudio")
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("make", help="make a QR code from text or a web address")
    m.add_argument("text")
    m.add_argument("-o", "--output", required=True)
    m.add_argument("--url", action="store_true", help="treat the text as a web address (adds https:// if missing)")
    _style_args(m)
    w = sub.add_parser("wifi", help="a code that joins a Wi-Fi network")
    w.add_argument("ssid")
    w.add_argument("password", nargs="?", default="")
    w.add_argument("--security", choices=["WPA", "WEP", "nopass"], default="WPA")
    w.add_argument("--hidden", action="store_true")
    w.add_argument("-o", "--output", required=True)
    _style_args(w)
    r = sub.add_parser("read", help="read QR codes from pictures")
    r.add_argument("files", nargs="+")
    b = sub.add_parser("batch", help="many codes from a .txt or .csv list")
    b.add_argument("list")
    b.add_argument("-o", "--output", required=True, help="folder")
    b.add_argument("-f", "--format", choices=list(render.FORMATS), default="png")
    _style_args(b)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "make":
            return _make(payloads.url(a.text) if a.url else a.text, a)
        if a.cmd == "wifi":
            return _make(payloads.wifi(a.ssid, a.password, a.security, a.hidden), a)
        if a.cmd == "read":
            code = 0
            for f in a.files:
                try:
                    found = reader.read_file(f)
                except Exception as e:
                    print(f"{f}: could not open ({e})")
                    code = 1
                    continue
                if not found:
                    print(f"{f}: no QR code found")
                    code = 1
                for t in found:
                    print(f"{f}: [{payloads.describe(t)[1]}] {t}")
            return code
        if a.cmd == "batch":
            items = batch.read_list(a.list)
            if not items:
                print("The list is empty.")
                return 1
            saved, failed = batch.make_all(items, _style(a), a.output, a.format, a.size)
            print(f"Saved {len(saved)} code(s) in {a.output}" + (f"; {len(failed)} failed" if failed else ""))
            for c, e in failed:
                print(f"  {c[:40]}: {e}")
            return 0 if not failed else 1
    except (ValueError, OSError) as e:
        print("Error:", e, file=sys.stderr)
        return 2
    return 0
