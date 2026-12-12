"""Make many QR codes from a list: a text file (one entry per line) or a CSV (column 1 = content, optional column 2 = file name)."""
import csv
import os
import re

from . import render


def read_list(path):
    """Returns [(content, name_or_None)]. Empty lines are skipped."""
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        raw = f.read()
    rows = []
    if path.lower().endswith(".csv"):
        for r in csv.reader(raw.splitlines()):
            if r and r[0].strip():
                rows.append((r[0].strip(), r[1].strip() if len(r) > 1 and r[1].strip() else None))
        if rows and rows[0][0].lower() in ("text", "content", "url", "link") :
            rows = rows[1:]                              # a header row
    else:
        rows = [(ln.strip(), None) for ln in raw.splitlines() if ln.strip()]
    return rows


def safe_name(s, limit=50):
    s = re.sub(r"^https?://", "", s)
    s = re.sub(r"[^\w.-]+", "_", s, flags=re.UNICODE).strip("._")
    return (s or "qr")[:limit]


def unique_path(folder, stem, ext):
    p = os.path.join(folder, f"{stem}.{ext}")
    n = 2
    while os.path.exists(p):
        p = os.path.join(folder, f"{stem} ({n}).{ext}")
        n += 1
    return p


def make_all(items, style, folder, fmt="png", size=1024, progress=None, cancelled=lambda: False):
    """items: [(content, name_or_None)]. Returns (saved_paths, [(content, error)])."""
    os.makedirs(folder, exist_ok=True)
    saved, failed = [], []
    for i, (content, name) in enumerate(items):
        if cancelled():
            break
        if progress:
            progress(i, len(items))
        try:
            path = unique_path(folder, safe_name(name or content), fmt)
            render.save(content, style, path, size)
            saved.append(path)
        except Exception as e:
            failed.append((content, str(e)))
    if progress:
        progress(len(items), len(items))
    return saved, failed
