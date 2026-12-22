"""PyInstaller runtime hook included only in the self-contained offline build."""
import os
from pathlib import Path
import sys

# Executed before importing src or the native inference libraries. Resolve against
# the executable so moving the complete tree never depends on the working directory.
sys._simultrans_offline_bundle = True
os.environ["SIMULTRANS_MODEL_DIR"] = str(Path(sys.executable).resolve().parents[1] / "models")
os.environ["SIMULTRANS_OFFLINE"] = "1"
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
