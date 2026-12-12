"""Draws a QR code in PNG (and other picture formats) or SVG, with colours, shapes and an optional logo.
One 'layout' (a list of shapes in module units) feeds both outputs, so they always look the same."""
import base64
import io
import math
import os
from dataclasses import dataclass, replace

import numpy as np
import segno
from PIL import Image, ImageDraw

BODY_SHAPES = ["square", "rounded", "dots", "small"]
EYE_SHAPES = ["square", "rounded", "circle"]
BODY_LABELS = {"square": "Squares", "rounded": "Smooth (joined)", "dots": "Dots", "small": "Small squares"}
EYE_LABELS = {"square": "Square", "rounded": "Rounded", "circle": "Circle"}
ERROR_LABELS = {"auto": "Automatic", "L": "Low (7%)", "M": "Medium (15%)", "Q": "Quartile (25%)", "H": "High (30%)"}


@dataclass
class Style:
    fg: tuple = (0, 0, 0)
    bg: tuple = (255, 255, 255)
    transparent: bool = False
    gradient: tuple = None            # second colour: fg fades to it
    gradient_dir: str = "diagonal"    # horizontal / vertical / diagonal
    body: str = "square"
    eye: str = "square"
    eye_color: tuple = None           # None = same as fg
    border: int = 4                   # empty margin, in modules (4 is the standard)
    error: str = "auto"               # auto: M, or H when there is a logo
    logo: str = None                  # path to a picture
    logo_scale: float = 0.22          # logo side as a share of the code side
    logo_pad: bool = True             # a clean patch behind the logo


def make_code(text, style):
    if not text:
        raise ValueError("There is nothing to put in the QR code yet.")
    err = style.error
    if err == "auto":
        err = "H" if style.logo else "M"
    try:
        return segno.make(text, error=err, micro=False, boost_error=False)
    except segno.DataOverflowError:
        raise ValueError("That is too much for one QR code. Shorten the text (a QR code holds up to about 2,900 characters).")


def matrix_of(qr):
    return [[bool(v) for v in row] for row in qr.matrix]


def _in_finder(x, y, n):
    return (x < 7 and y < 7) or (x >= n - 7 and y < 7) or (x < 7 and y >= n - 7)


def _eyes(n):
    return [(0, 0), (n - 7, 0), (0, n - 7)]


# ---------------------------------------------------------------- layout (module units)
def layout(m, style):
    """Returns (body, eyes). body: list of (x, y, w, h, radii4, is_circle). eyes: list of (x, y)."""
    n = len(m)

    def dark(x, y):
        return 0 <= x < n and 0 <= y < n and m[y][x]

    body = []
    for y in range(n):
        for x in range(n):
            if not m[y][x] or _in_finder(x, y, n):
                continue
            if style.body == "square":
                body.append((x, y, 1, 1, (0, 0, 0, 0), False))
            elif style.body == "small":
                body.append((x + 0.1, y + 0.1, 0.8, 0.8, (0, 0, 0, 0), False))
            elif style.body == "dots":
                body.append((x + 0.06, y + 0.06, 0.88, 0.88, (0.44,) * 4, True))
            else:                                                       # rounded: round a corner where no neighbour touches it
                up, down, left, right = dark(x, y - 1), dark(x, y + 1), dark(x - 1, y), dark(x + 1, y)
                r = 0.5
                body.append((x, y, 1, 1, (r if not (up or left) else 0, r if not (up or right) else 0,
                                          r if not (down or right) else 0, r if not (down or left) else 0), False))
    return body, _eyes(n)


def _eye_shapes(style):
    """(outer_radius, hole_radius, inner_radius, circle?) in module units."""
    if style.eye == "square":
        return 0, 0, 0, False
    if style.eye == "rounded":
        return 1.5, 1.0, 0.6, False
    return 3.5, 2.5, 1.5, True


# ---------------------------------------------------------------- colours
def _lum(c):
    def f(v):
        v = v / 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2])


def contrast(a, b):
    la, lb = _lum(a), _lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def min_contrast(style):
    """The weakest contrast between a code colour and its background (a transparent background counts as white)."""
    cols = [style.fg] + ([style.gradient] if style.gradient else []) + ([style.eye_color] if style.eye_color else [])
    bg = (255, 255, 255) if style.transparent else style.bg
    return min(contrast(c, bg) for c in cols)


def warnings(style):
    """Plain-language reasons why a code might be hard to scan."""
    out = []
    cols = [style.fg] + ([style.gradient] if style.gradient else []) + ([style.eye_color] if style.eye_color else [])
    bg = style.bg
    if style.transparent:
        out.append("The background is transparent: place the code on a light, plain area.")
        bg = (255, 255, 255)
    for c in cols:
        if _lum(c) > _lum(bg):
            out.append("The code is lighter than its background. Many scanners cannot read inverted codes; dark on light is safest.")
            break
    low = min(contrast(c, bg) for c in cols)
    if low < 3:
        out.append(f"The colours are too close together (contrast {low:.1f}:1; aim for 4:1 or more).")
    elif low < 4.5:
        out.append(f"The contrast is a bit low ({low:.1f}:1). Darker code colours scan more reliably.")
    if style.eye == "circle":
        out.append("Circle corner marks are read by most phones but not by every scanner app: test your code.")
    if style.border < 2:
        out.append("The empty margin is very small; some scanners need about 4 modules.")
    if style.logo and style.logo_scale > 0.3:
        out.append("The logo is large; it may stop the code from scanning. Use the scan check.")
    if style.logo and style.error in ("L", "M"):
        out.append("A logo covers part of the code: use error correction 'High' or 'Automatic'.")
    return out


# ---------------------------------------------------------------- PNG
def _rrect(d, b, radii):
    """A filled rectangle (inclusive pixel box b) with a different round-off per corner: top-left, top-right, bottom-right, bottom-left."""
    x0, y0, x1, y1 = [int(v) for v in b]
    d.rectangle([x0, y0, x1, y1], fill=255)
    tl, tr, br, bl = radii
    if tl > 0:
        d.rectangle([x0, y0, x0 + tl - 1, y0 + tl - 1], fill=0)
        d.pieslice([x0, y0, x0 + 2 * tl - 1, y0 + 2 * tl - 1], 180, 270, fill=255)
    if tr > 0:
        d.rectangle([x1 - tr + 1, y0, x1, y0 + tr - 1], fill=0)
        d.pieslice([x1 - 2 * tr + 1, y0, x1, y0 + 2 * tr - 1], 270, 360, fill=255)
    if br > 0:
        d.rectangle([x1 - br + 1, y1 - br + 1, x1, y1], fill=0)
        d.pieslice([x1 - 2 * br + 1, y1 - 2 * br + 1, x1, y1], 0, 90, fill=255)
    if bl > 0:
        d.rectangle([x0, y1 - bl + 1, x0 + bl - 1, y1], fill=0)
        d.pieslice([x0, y1 - 2 * bl + 1, x0 + 2 * bl - 1, y1], 90, 180, fill=255)


def _gradient_array(w, h, c1, c2, direction):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    if direction == "horizontal":
        t = xx / max(w - 1, 1)
    elif direction == "vertical":
        t = yy / max(h - 1, 1)
    else:
        t = (xx / max(w - 1, 1) + yy / max(h - 1, 1)) / 2
    c1, c2 = np.array(c1, np.float32), np.array(c2, np.float32)
    return (c1 + (c2 - c1) * t[..., None]).astype(np.uint8)


def _load_logo(path):
    im = Image.open(path)
    from PIL import ImageOps
    im = ImageOps.exif_transpose(im)
    return im.convert("RGBA")


def render_png(text, style=None, size=1024, qr=None):
    """Returns a PIL image (RGBA) whose side is a whole number of pixels per module (close to `size`)."""
    style = style or Style()
    qr = qr or make_code(text, style)
    m = matrix_of(qr)
    n = len(m)
    total = n + 2 * style.border
    mp = max(1, int(round(size / total)))                       # pixels per module in the result
    ss = max(1, min(4, 4096 // (total * mp)))                   # drawing detail: more = smoother edges
    u = mp * ss
    side = total * u
    off = style.border * u
    body, eyes = layout(m, style)

    def box(x, y, w, h):
        return [off + x * u, off + y * u, off + (x + w) * u - 1, off + (y + h) * u - 1]

    body_mask = Image.new("L", (side, side), 0)
    d = ImageDraw.Draw(body_mask)
    for x, y, w, h, r, circ in body:
        if circ:
            d.ellipse(box(x, y, w, h), fill=255)
        elif any(r):
            _rrect(d, box(x, y, w, h), [int(round(min(v * u, (min(w, h) * u) / 2))) for v in r])
        else:
            d.rectangle(box(x, y, w, h), fill=255)
    eye_mask = Image.new("L", (side, side), 0)
    de = ImageDraw.Draw(eye_mask)
    ro, rh, ri, circ = _eye_shapes(style)

    def shape(dr, x, y, s, r, fill):
        if circ:
            dr.ellipse(box(x, y, s, s), fill=fill)
        elif r:
            dr.rounded_rectangle(box(x, y, s, s), radius=r * u, fill=fill)
        else:
            dr.rectangle(box(x, y, s, s), fill=fill)
    for ex, ey in eyes:
        shape(de, ex, ey, 7, ro, 255)
        shape(de, ex + 1, ey + 1, 5, rh, 0)
        shape(de, ex + 2, ey + 2, 3, ri, 255)

    if style.transparent:
        canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    else:
        canvas = Image.new("RGBA", (side, side), tuple(style.bg) + (255,))
    inner = side - 2 * off
    if style.gradient:
        grad = np.zeros((side, side, 3), np.uint8)
        grad[off:off + inner, off:off + inner] = _gradient_array(inner, inner, style.fg, style.gradient, style.gradient_dir)
        grad[:off] = grad[off:off + 1].repeat(off, 0) if off else grad[:off]
        fill_body = Image.fromarray(grad, "RGB")
        # extend the edges of the gradient so nothing outside the code area matters
        fill_body = fill_body.convert("RGBA")
    else:
        fill_body = Image.new("RGBA", (side, side), tuple(style.fg) + (255,))
    eye_col = style.eye_color or None
    if eye_col is not None:
        fill_eye = Image.new("RGBA", (side, side), tuple(eye_col) + (255,))
    else:
        fill_eye = fill_body
    canvas.paste(fill_body, (0, 0), body_mask)
    canvas.paste(fill_eye, (0, 0), eye_mask)

    if style.logo:
        logo = _load_logo(style.logo)
        box_side = int(inner * min(max(style.logo_scale, 0.05), 0.4))
        s = min(box_side / logo.width, box_side / logo.height)
        lw, lh = max(1, int(logo.width * s)), max(1, int(logo.height * s))
        logo = logo.resize((lw, lh), Image.LANCZOS)
        cx = cy = side // 2
        if style.logo_pad:
            pad = int(u * 0.8)
            patch = Image.new("RGBA", (lw + 2 * pad, lh + 2 * pad), (0, 0, 0, 0))
            ImageDraw.Draw(patch).rounded_rectangle([0, 0, patch.width - 1, patch.height - 1], radius=pad,
                                                    fill=tuple(style.bg) + (255,))
            canvas.alpha_composite(patch, (cx - patch.width // 2, cy - patch.height // 2))
        canvas.alpha_composite(logo, (cx - lw // 2, cy - lh // 2))
    if ss > 1:
        canvas = canvas.resize((total * mp, total * mp), Image.LANCZOS)
    return canvas


def flatten(img, bg=(255, 255, 255)):
    """RGBA -> RGB on a solid colour (for JPG)."""
    base = Image.new("RGB", img.size, tuple(bg))
    base.paste(img, (0, 0), img.getchannel("A"))
    return base


# ---------------------------------------------------------------- SVG
def _rr(x, y, w, h, r):
    tl, tr, br, bl = r
    f = lambda v: f"{v:.4g}"
    p = [f"M{f(x + tl)} {f(y)}", f"H{f(x + w - tr)}"]
    if tr:
        p.append(f"A{f(tr)} {f(tr)} 0 0 1 {f(x + w)} {f(y + tr)}")
    p.append(f"V{f(y + h - br)}")
    if br:
        p.append(f"A{f(br)} {f(br)} 0 0 1 {f(x + w - br)} {f(y + h)}")
    p.append(f"H{f(x + bl)}")
    if bl:
        p.append(f"A{f(bl)} {f(bl)} 0 0 1 {f(x)} {f(y + h - bl)}")
    p.append(f"V{f(y + tl)}")
    if tl:
        p.append(f"A{f(tl)} {f(tl)} 0 0 1 {f(x + tl)} {f(y)}")
    return "".join(p) + "Z"


def _circle(cx, cy, r):
    f = lambda v: f"{v:.4g}"
    return f"M{f(cx - r)} {f(cy)}A{f(r)} {f(r)} 0 1 0 {f(cx + r)} {f(cy)}A{f(r)} {f(r)} 0 1 0 {f(cx - r)} {f(cy)}Z"


def _hex(c):
    return "#%02x%02x%02x" % tuple(int(v) for v in c)


def render_svg(text, style=None, size=1024, qr=None):
    style = style or Style()
    qr = qr or make_code(text, style)
    m = matrix_of(qr)
    n = len(m)
    total = n + 2 * style.border
    b = style.border
    body, eyes = layout(m, style)
    ro, rh, ri, circ = _eye_shapes(style)
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 {total} {total}" '
             f'width="{size}" height="{size}"' + (' shape-rendering="crispEdges"' if style.body in ("square",) and style.eye == "square" else "") + ">"]
    defs, fill = "", _hex(style.fg)
    if style.gradient:
        x2, y2 = {"horizontal": (1, 0), "vertical": (0, 1)}.get(style.gradient_dir, (1, 1))
        defs = (f'<defs><linearGradient id="g" gradientUnits="userSpaceOnUse" x1="{b}" y1="{b}" x2="{b + n * x2}" y2="{b + n * y2}">'
                f'<stop offset="0" stop-color="{_hex(style.fg)}"/><stop offset="1" stop-color="{_hex(style.gradient)}"/></linearGradient></defs>')
        fill = "url(#g)"
    parts.append(defs)
    if not style.transparent:
        parts.append(f'<rect width="{total}" height="{total}" fill="{_hex(style.bg)}"/>')
    d = []
    for x, y, w, h, r, c in body:
        if c:
            d.append(_circle(b + x + w / 2, b + y + h / 2, w / 2))
        else:
            d.append(_rr(b + x, b + y, w, h, r))
    parts.append(f'<path fill="{fill}" d="{"".join(d)}"/>')

    def eye_path(x, y, s, r):
        return _circle(x + s / 2, y + s / 2, s / 2) if circ else _rr(x, y, s, s, (r,) * 4)
    ep = []
    for ex, ey in eyes:
        ep.append(eye_path(b + ex, b + ey, 7, ro) + eye_path(b + ex + 1, b + ey + 1, 5, rh))
    inner = [eye_path(b + ex + 2, b + ey + 2, 3, ri) for ex, ey in eyes]
    ecol = _hex(style.eye_color) if style.eye_color else fill
    parts.append(f'<path fill="{ecol}" fill-rule="evenodd" d="{"".join(ep)}"/>')
    parts.append(f'<path fill="{ecol}" d="{"".join(inner)}"/>')
    if style.logo:
        logo = _load_logo(style.logo)
        box_side = n * min(max(style.logo_scale, 0.05), 0.4)
        s = min(box_side / logo.width, box_side / logo.height)
        lw, lh = logo.width * s, logo.height * s
        cx = cy = total / 2
        if style.logo_pad:
            pad = 0.8
            parts.append(f'<rect x="{cx - lw / 2 - pad:.4g}" y="{cy - lh / 2 - pad:.4g}" width="{lw + 2 * pad:.4g}" height="{lh + 2 * pad:.4g}" '
                         f'rx="{pad:.4g}" fill="{_hex(style.bg)}"/>')
        buf = io.BytesIO()
        small = logo.copy()
        small.thumbnail((512, 512))
        small.save(buf, "PNG")
        uri = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
        parts.append(f'<image x="{cx - lw / 2:.4g}" y="{cy - lh / 2:.4g}" width="{lw:.4g}" height="{lh:.4g}" href="{uri}"/>')
    parts.append("</svg>")
    return "".join(parts)


# ---------------------------------------------------------------- saving
FORMATS = {"png": "PNG (transparent allowed)", "svg": "SVG (sharp at any size)", "jpg": "JPG", "webp": "WebP"}


def save(text, style, path, size=1024):
    """Writes the code to `path` (format from its extension). Returns the path."""
    ext = os.path.splitext(path)[1].lower().lstrip(".")
    if ext == "svg":
        with open(path, "w", encoding="utf-8") as f:
            f.write(render_svg(text, style, size))
        return path
    img = render_png(text, style, size)
    if ext in ("jpg", "jpeg"):
        flatten(img, style.bg).save(path, quality=95, subsampling=0)
    elif ext == "webp":
        img.save(path, lossless=True)
    else:
        img.save(path)
    return path
