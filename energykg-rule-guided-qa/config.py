"""Select the dataset for the shared AMIE and SPaRKLE stages."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PIPELINE = os.environ.get("PIPELINE", "A")
if PIPELINE not in ("A", "B"):
    raise ValueError("PIPELINE must be A or B")
DATA = ROOT / "data" / PIPELINE
RESULTS = ROOT / "results" / PIPELINE
