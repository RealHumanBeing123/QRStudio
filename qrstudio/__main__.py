import sys

CLI_WORDS = {"make", "wifi", "read", "batch", "-h", "--help"}

if len(sys.argv) > 1 and sys.argv[1] in CLI_WORDS:
    from .cli import main
    sys.exit(main())
from .ui import run
sys.exit(run())
