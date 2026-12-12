# QR Studio

Make and read QR codes on your own computer. Nothing is uploaded and no internet is needed (not even once: there
are no models to download).

## What it does

- **Makes codes for many things:** plain text, a web address, a Wi-Fi network (scan to join), a contact card (vCard),
  an email, a text message, a phone number, a map location and a calendar event. You fill in simple boxes and
  QR Studio writes the exact text the code needs (special characters in Wi-Fi names/passwords are handled).
- **Design it:** code colour and background (or transparent), a fade between two colours, four dot shapes
  (squares, smooth joined, dots, small squares), three corner-mark shapes, your own colour for the corner marks,
  the empty margin, error correction, and five ready-made quick styles.
- **Logo in the middle:** pick a picture; the code switches to high error correction automatically.
- **Live preview** with a scan check: after every change QR Studio draws your code and tries to read it back,
  and warns about low contrast, light-on-dark colours, big logos and so on.
- **Save** as PNG, SVG (sharp at any size, good for printing), JPG or WebP, or **copy the picture** to paste into a document.
- **Many at once:** give it a `.txt` (one entry per line) or a `.csv` (column 1 = content, optional column 2 = file name)
  and it makes a file for each. It never overwrites: `code.png` then `code (2).png`.
- **Read a code** from a picture file or from the clipboard (for example a screenshot) and see what it says
  (Wi-Fi, contact, link ...). A link can be opened, or turned into a new code.
- Dark mode: **View > Theme**.

<img width="1920" height="1051" alt="QR" src="https://github.com/user-attachments/assets/b20090c2-14ba-461f-8fca-fa13465b3b73" />

## How to run it (Windows)

1. Double-click `install_and_run.bat` the first time. It uses your Python 3.11 to 3.13 if you have one; otherwise it
   downloads a private Python 3.12 (about 30 MB, no admin rights). Internet is needed for this install only.
2. Next time, double-click `run_qrstudio.bat`.
3. For a normal program (`QRStudio.exe`), double-click `build_exe.bat`; the result appears in `dist\QRStudio`.

## Tips for codes that scan well

- Dark code on a light background is the safest. Light-on-dark ("inverted") codes fail on many scanners.
- Keep strong contrast (4:1 or more) and the empty margin (4 squares).
- Keep a logo small (about 20-25% of the width). Shorter text = a simpler, easier code.
- Print at least 2 cm (0.8 in) wide. Always test the final print or screen with a phone.

## Honest notes

- The scan check uses OpenCV's QR reader, which is **stricter than most phones in some ways and weaker in others**.
  A tick is a good sign, not a promise; a cross means "test it with a phone" (the fancy combinations, especially
  *circle* corner marks, are the ones it struggles with, and the app warns about them).
- Tested with automated tests (45) on Linux: every dot shape, colours, gradients, logo, transparent, SVG (also drawn in
  a real browser and read back), batch, command line and the window itself. **I have not tested with real phones,
  printed codes, or on Windows** (the `.bat` scripts and `.exe` build are untested).
- One QR code holds up to roughly 2,900 characters; longer text gets a clear message instead of a code.
- Codes are static: they contain the text itself. They are not "dynamic" codes that can be changed later and they
  carry no tracking.

## Command line (optional)

```
python -m qrstudio make "example.com" --url -o code.png --body rounded --fg #102a5a --check
python -m qrstudio wifi "My Network" "password" -o wifi.svg
python -m qrstudio read screenshot.png
python -m qrstudio batch list.csv -o codes -f svg
```

## Project files

- `qrstudio/payloads.py` - turns your details into the text a code needs. No window, no drawing.
- `qrstudio/render.py` - draws codes (PNG, SVG, JPG, WebP), colours, shapes, logo, warnings.
- `qrstudio/reader.py` - reads codes from pictures and runs the scan check.
- `qrstudio/batch.py` - lists to many codes.
- `qrstudio/ui.py`, `qrstudio/theme.py` - the window and dark mode.
- `qrstudio/cli.py` - the command line.
- `tests/` - automated tests (`pip install -r requirements-dev.txt`, then `python -m pytest`).

QR encoding by [Segno](https://github.com/heuer/segno) (BSD licence).
