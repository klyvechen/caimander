"""A desktop notification, for the one thing worth interrupting the user for: the guard has stopped working."""
import subprocess
import sys


def send(text, title="caimander"):
    """Show text as a macOS notification. True if it was handed over. The words are fixed text and a number
    (nothing from a card or a path); other systems are skipped.
    shortcut: macOS only (osascript); Linux (notify-send) and Windows when someone asks for them."""
    if sys.platform != "darwin" or '"' in text + title or "\\" in text + title:
        return False
    try:
        done = subprocess.run(["osascript", "-e", 'display notification "%s" with title "%s"' % (text, title)],
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0
