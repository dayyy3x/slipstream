"""Started by Slipstream.exe (the desktop shortcut). Practice mode only."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

if sys.platform != "win32" or sys.version_info < (3, 10):
    sys.exit("Slipstream needs Windows and Python 3.10 or newer.")

from skydive.launcher import main  # noqa: E402

if __name__ == "__main__":
    main()
