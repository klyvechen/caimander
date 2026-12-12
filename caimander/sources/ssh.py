"""Status directories on another machine, read-only over ssh."""
import base64
import json

from .. import spec
from . import command
from .base import Source, Unavailable
from .files import is_status_name, newest_per_agent, snapshot

MAX_FILES = 100
MAX_OUTPUT = MAX_FILES * (spec.MAX_BYTES * 4 // 3 + 512)

# Fed to "python3 -I -" on the other side; the only variable part is DIRS, from the user's config.
SCRIPT = """
import base64, json, os, stat
out = []
for d in DIRS:
    d = os.path.expanduser(d)
    try:
        names = sorted(os.listdir(d))
    except OSError:
        continue
    for name in names:
        if len(out) >= %d or not name.endswith(".json") or name.startswith("."):
            continue
        data = None
        try:
            fd = os.open(os.path.join(d, name), os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
            try:
                if stat.S_ISREG(os.fstat(fd).st_mode):
                    data = b""
                    while len(data) <= %d:
                        chunk = os.read(fd, %d - len(data))
                        if not chunk:
                            break
                        data += chunk
                    data = base64.b64encode(data).decode()
            finally:
                os.close(fd)
        except FileNotFoundError:
            continue
        except OSError:
            data = None
        out.append([name, data])
print(json.dumps(out))
""" % (MAX_FILES, spec.MAX_BYTES, spec.MAX_BYTES + 1)


def remote_path(program):
    """A program as written into the command line over there. "~/" becomes "$HOME"/; config has checked the rest."""
    return '"$HOME"/' + program[2:] if program.startswith("~/") else program


def ssh_args(host, remote_command):
    return ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", "--", host, remote_command]


class SshSource(Source):
    def __init__(self, host, dirs, machine):
        self.host, self.dirs, self.machine = host, list(dirs), machine

    def collect(self):
        script = "DIRS = %s\n%s" % (ascii(self.dirs), SCRIPT)
        out = command.run(ssh_args(self.host, "python3 -I -"), script.encode(), MAX_OUTPUT)
        return self.parse(out)

    def parse(self, out):
        snaps = []
        try:
            for name, data in json.loads(out.decode("ascii")):
                if not is_status_name(name):
                    continue
                result = (spec.Result("bad") if data is None else
                          spec.parse(base64.b64decode(data, validate=True), name[:-5]))
                snaps.append(snapshot(self.machine, name[:-5], result))
        except (ValueError, TypeError, AttributeError, RecursionError):
            raise Unavailable()
        return newest_per_agent(snaps)
