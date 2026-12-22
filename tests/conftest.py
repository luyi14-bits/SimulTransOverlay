"""Use the project package and headless Qt without registering desktop shortcuts."""
import os
import sys
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Initialize the bundled Visual C++ runtime before test modules import NumPy or Qt.
import src  # noqa: E402,F401
