"""The two file operations the guard, config and ledger code share. Light: imports nothing of caimander."""
import os
import stat


def read_regular(path, limit):
    """Up to limit+1 bytes of a regular file, opened without following a link or blocking.

    FileNotFoundError when it is missing, another OSError for anything else (a link, a pipe, no permission)."""
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError("not a regular file")
        return os.read(fd, limit + 1)
    finally:
        os.close(fd)


def write_atomic(path, text, mode=0o600):
    """Write text to a new private file next to path (made with O_EXCL), then rename it over: no one sees half a file,
    and nothing planted under the temporary name is followed."""
    import tempfile  # not at the top: the hook starts without it
    fd, temp = tempfile.mkstemp(dir=os.path.dirname(path) or ".", prefix=".caimander-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(temp, mode)
        os.replace(temp, path)
    except BaseException:
        try:
            os.unlink(temp)
        except OSError:
            pass
        raise
