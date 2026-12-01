import os
import tempfile
from datetime import date

# The API reads LAKE_URL at import: point it at a small lake built for the tests.
LAKE_DIR = tempfile.mkdtemp(prefix="lake-test-")
os.environ["LAKE_URL"] = f"file://{LAKE_DIR}"

from sim.jobs.generate import run  # noqa: E402
from sim.lake import Lake  # noqa: E402

THROUGH = date(2026, 3, 14)
run(Lake(os.environ["LAKE_URL"]), seed=7, through=THROUGH)
