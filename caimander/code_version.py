"""A fingerprint of the program's own files, so a long-running board can tell that the code on disk is no longer the code it loaded."""
import hashlib
import os

ROOT = os.path.dirname(os.path.abspath(__file__))


def fingerprint(root=None):
    """A hash of the relative names and contents of every .py file under the package (no git needed). Unreadable files
    count by name, so a file that cannot be read changes nothing by itself being unreadable twice."""
    root = root or ROOT
    digest = hashlib.sha256()
    for folder, folders, files in os.walk(root):
        folders[:] = sorted(f for f in folders if f != "__pycache__")
        for name in sorted(files):
            if not name.endswith(".py"):
                continue
            path = os.path.join(folder, name)
            digest.update(os.path.relpath(path, root).encode("utf-8", "replace") + b"\0")
            try:
                with open(path, "rb") as f:
                    digest.update(f.read())
            except OSError:
                digest.update(b"?")
    return digest.hexdigest()
