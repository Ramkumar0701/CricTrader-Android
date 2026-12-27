"""Shared writable data directory for local and cloud deployments."""
import os
from pathlib import Path

_DEFAULT_DATA_DIR = Path(__file__).resolve().parents[1] / "data"
DATA_DIR = Path(os.getenv("CRICTRADER_DATA_DIR", str(_DEFAULT_DATA_DIR))).expanduser().resolve()
DATA_DIR.mkdir(parents=True, exist_ok=True)


def get_data_dir() -> Path:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    return DATA_DIR
