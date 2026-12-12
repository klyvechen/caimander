"""Tests never touch the real home directory (~/.cache/caimander, ~/.claude): each run gets a throw-away HOME."""
import atexit
import os
import shutil
import tempfile

_HOME = tempfile.mkdtemp()
atexit.register(shutil.rmtree, _HOME, True)
os.environ["HOME"] = _HOME
