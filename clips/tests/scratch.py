"""A temporary folder for a self-test, removed when the test ends (they had left 14 GB behind in one night).
KEEP_TEST_FILES=1 keeps it, to look into a failure."""
import atexit
import os
import shutil
import tempfile


def scratch() -> str:
    d = tempfile.mkdtemp(prefix="clips-test-")
    if not os.environ.get("KEEP_TEST_FILES"):
        atexit.register(shutil.rmtree, d, ignore_errors=True)
    return d
