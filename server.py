"""Entry point used by Claude. Adds its own folder to the path, so any working directory is fine."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

if sys.platform != "win32" or sys.version_info < (3, 10):
    sys.exit("The Skydive-like harness needs Windows and Python 3.10 or newer.")

from skydive.adapters.mcp_server import main  # noqa: E402

if __name__ == "__main__":
    main()
