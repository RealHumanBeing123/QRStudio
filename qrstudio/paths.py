"""Where QR Studio keeps its small settings/history files."""
import os
import sys
from pathlib import Path


def app_home() -> Path:
    env = os.environ.get("QRSTUDIO_HOME")
    if env:
        p = Path(env)
    elif sys.platform.startswith("win"):
        p = Path(os.environ.get("APPDATA", str(Path.home()))) / "QRStudio"
    else:
        p = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local" / "share"))) / "QRStudio"
    p.mkdir(parents=True, exist_ok=True)
    return p
