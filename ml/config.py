"""Settings shared by every step. Change a number here and the whole project follows."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"          # the Elliptic Bitcoin dataset
WORK = ROOT / "work"          # large intermediate files, safe to delete and rebuild
RESULTS = ROOT / "results"    # what the website reads

BANKS = ["Aurora Bank", "Borealis Credit", "Cobalt Trust"]
SHARED = 3                    # owner number of the shared, unlabelled transactions
SHARED_FRACTION = 0.15

FIRST_LIVE_STEP, LAST_STEP = 35, 49   # models go live at step 35 and are tested until step 49
SHIFT_STEP = 43                       # a dark market closed here and fraud changed suddenly

# label delay: how many time steps a bank needs to confirm whether a transaction was fraud
MAX_DELAY = 8
FEATURES = [f"local_{i}" for i in range(1, 94)] + [f"agg_{i}" for i in range(1, 73)]
