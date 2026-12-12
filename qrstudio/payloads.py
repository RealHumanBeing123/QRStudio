"""Turns what you type (a web address, Wi-Fi details, a contact ...) into the exact text a QR code must contain.
No window and no drawing here: just text rules, so it is easy to test."""
import re
from datetime import datetime

TYPES = ["text", "url", "wifi", "contact", "email", "sms", "phone", "location", "event"]
LABELS = {"text": "Plain text", "url": "Web address", "wifi": "Wi-Fi network", "contact": "Contact card", "email": "Email",
          "sms": "Text message", "phone": "Phone number", "location": "Map location", "event": "Calendar event"}


def _esc_wifi(s):
    """Wi-Fi codes need a backslash before  \\ ; , : and the double quote."""
    out = []
    for ch in s:
        if ch in (chr(92), ";", ",", ":", chr(34)):
            out.append(chr(92))
        out.append(ch)
    return "".join(out)


def _esc_v(s):
    """Escape text for vCard / iCalendar values."""
    return s.replace("\\", "\\\\").replace("\n", "\\n").replace(",", "\\,").replace(";", "\\;")


def url(address):
    a = address.strip()
    if not a:
        return ""
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", a) and not re.match(r"^[^/\s]+:\d+(/|$)", a):
        return a                                        # already has https:, mailto:, ...
    return "https://" + a


def wifi(ssid, password="", security="WPA", hidden=False):
    """security: WPA (also WPA2/WPA3), WEP or nopass."""
    if not ssid:
        return ""
    if security == "nopass" or not password:
        security, password = "nopass", ""
    out = f"WIFI:T:{security};S:{_esc_wifi(ssid)};"
    if password:
        out += f"P:{_esc_wifi(password)};"
    if hidden:
        out += "H:true;"
    return out + ";"


def contact(name="", org="", title="", phone="", mobile="", email="", website="", address="", note=""):
    if not (name or org or phone or mobile or email):
        return ""
    parts = name.strip().split()
    family, given = (parts[-1], " ".join(parts[:-1])) if len(parts) > 1 else ("", name.strip())
    lines = ["BEGIN:VCARD", "VERSION:3.0", f"N:{_esc_v(family)};{_esc_v(given)};;;", f"FN:{_esc_v(name.strip() or org)}"]
    for tag, val in (("ORG", org), ("TITLE", title)):
        if val:
            lines.append(f"{tag}:{_esc_v(val)}")
    if phone:
        lines.append(f"TEL;TYPE=WORK,VOICE:{phone.strip()}")
    if mobile:
        lines.append(f"TEL;TYPE=CELL:{mobile.strip()}")
    if email:
        lines.append(f"EMAIL:{email.strip()}")
    if website:
        lines.append(f"URL:{url(website)}")
    if address:
        lines.append(f"ADR:;;{_esc_v(address)};;;;")
    if note:
        lines.append(f"NOTE:{_esc_v(note)}")
    lines.append("END:VCARD")
    return "\n".join(lines)


def email(to, subject="", body=""):
    if not to.strip():
        return ""
    from urllib.parse import quote
    q = []
    if subject:
        q.append("subject=" + quote(subject, safe=""))
    if body:
        q.append("body=" + quote(body, safe=""))
    return "mailto:" + to.strip() + ("?" + "&".join(q) if q else "")


def sms(number, message=""):
    if not number.strip():
        return ""
    return f"SMSTO:{_clean_phone(number)}:{message}"


def _clean_phone(n):
    return re.sub(r"[^\d+]", "", n)


def phone(number):
    n = _clean_phone(number)
    return "tel:" + n if n else ""


def location(lat, lon):
    try:
        la, lo = float(str(lat).replace(",", ".")), float(str(lon).replace(",", "."))
    except ValueError:
        return ""
    if not (-90 <= la <= 90 and -180 <= lo <= 180):
        return ""
    return f"geo:{la:.6f},{lo:.6f}"


def event(title, start, end=None, place="", description="", all_day=False):
    """start/end: datetime objects."""
    if not title or not start:
        return ""
    end = end or start
    f = "%Y%m%d" if all_day else "%Y%m%dT%H%M%S"
    lines = ["BEGIN:VEVENT", f"SUMMARY:{_esc_v(title)}",
             f"DTSTART{';VALUE=DATE' if all_day else ''}:{start.strftime(f)}", f"DTEND{';VALUE=DATE' if all_day else ''}:{end.strftime(f)}"]
    if place:
        lines.append(f"LOCATION:{_esc_v(place)}")
    if description:
        lines.append(f"DESCRIPTION:{_esc_v(description)}")
    lines.append("END:VEVENT")
    return "\n".join(lines)


def describe(text):
    """Guess what a scanned text is, for showing it nicely. Returns (type_key, short_human_text)."""
    t = text.strip()
    up = t.upper()
    if up.startswith("WIFI:"):
        m = re.search(r"S:((?:\\.|[^;])*);", t)
        ssid = re.sub(r"\\(.)", r"\1", m.group(1)) if m else "?"
        return "wifi", f"Wi-Fi network “{ssid}”"
    if up.startswith("BEGIN:VCARD"):
        m = re.search(r"^FN:(.*)$", t, re.M)
        return "contact", "Contact card" + (f": {m.group(1)}" if m else "")
    if up.startswith("BEGIN:VEVENT") or up.startswith("BEGIN:VCALENDAR"):
        m = re.search(r"^SUMMARY:(.*)$", t, re.M)
        return "event", "Calendar event" + (f": {m.group(1)}" if m else "")
    if up.startswith("MAILTO:"):
        return "email", "Email to " + t[7:].split("?")[0]
    if up.startswith("SMSTO:") or up.startswith("SMS:"):
        return "sms", "Text message to " + t.split(":")[1]
    if up.startswith("TEL:"):
        return "phone", "Phone number " + t[4:]
    if up.startswith("GEO:"):
        return "location", "Map location " + t[4:]
    if re.match(r"^https?://", t, re.I):
        return "url", "Web address"
    return "text", "Text"
