"""Reads QR codes from pictures (so you can check your own code, or scan a code in a screenshot)."""
import cv2
import numpy as np


def _variants(gray, strict=False):
    yield gray
    if not strict:
        yield cv2.bitwise_not(gray)
    h, w = gray.shape
    pad = max(20, max(h, w) // 8)
    padded = cv2.copyMakeBorder(gray, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=int(np.median(gray)))
    yield padded
    big = cv2.resize(padded, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    yield big
    for target in (800, 500, 350):                  # big pictures often read better when shrunk
        if max(h, w) > target * 1.2:
            s = target / max(h, w)
            small = cv2.resize(gray, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
            yield cv2.copyMakeBorder(small, 30, 30, 30, 30, cv2.BORDER_CONSTANT, value=int(np.median(gray)))
    for target in (700, 400):                       # a little blur joins up dots and thin shapes
        if max(h, w) > target:
            sc = target / max(h, w)
            small = cv2.resize(gray, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA)
            for k in (3, 5):
                yield cv2.copyMakeBorder(cv2.GaussianBlur(small, (k, k), 0), 30, 30, 30, 30, cv2.BORDER_CONSTANT, value=int(np.median(gray)))
    if not strict:
        yield cv2.adaptiveThreshold(padded, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 8)


def read(image, strict=False):
    """image: PIL image or numpy array (RGB/RGBA/gray). Returns a list of decoded texts (empty if none found)."""
    if not isinstance(image, np.ndarray):
        im = image.convert("RGBA")
        from PIL import Image
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        arr = np.asarray(Image.alpha_composite(bg, im).convert("RGB"))
    else:
        arr = image
    gray = arr if arr.ndim == 2 else cv2.cvtColor(arr[..., :3], cv2.COLOR_RGB2GRAY)
    detectors = [cv2.QRCodeDetector(), cv2.QRCodeDetectorAruco()]
    found = []
    for g in _variants(np.ascontiguousarray(gray), strict):
        for det in detectors:
            try:
                ok, texts, _pts, _ = det.detectAndDecodeMulti(g)
            except cv2.error:
                continue
            if ok:
                for t in texts:
                    if t and t not in found:
                        found.append(t)
        if found:
            break
    return found


def read_file(path):
    from PIL import Image
    with Image.open(path) as im:
        im.load()
        return read(im)


def verify(img, expected, strict=False):
    """True when a scanner finds exactly `expected` in the picture."""
    return expected in read(img, strict)


def scan_check(text, style, sizes=(300, 450, 600, 1024)):
    """Draws the code and tries to read it back. True if this program's test reader can read it.
    Phone scanners are usually more forgiving than this reader, but a 'False' is a good reason to test with a phone."""
    from . import render
    if render.min_contrast(style) < 3:               # a camera cannot tell these colours apart, even if a perfect image decodes
        return False
    qr = render.make_code(text, style)
    return any(verify(render.render_png(text, style, s, qr), text, strict=True) for s in sizes)
