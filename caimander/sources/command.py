"""Run a fixed external command with a time limit and an output limit."""
import os
import selectors
import subprocess
import time

from .base import Unavailable

TIMEOUT = 5


def run(args, input=b"", limit=1 << 20, timeout=TIMEOUT):
    try:
        proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL)
    except OSError:
        raise Unavailable()
    deadline = time.monotonic() + timeout
    out = b""
    try:
        try:
            proc.stdin.write(input)  # small and fixed, fits the pipe buffer
            proc.stdin.close()
        except BrokenPipeError:
            pass
        with selectors.DefaultSelector() as selector:
            selector.register(proc.stdout, selectors.EVENT_READ)
            while True:
                left = deadline - time.monotonic()
                if left <= 0 or not selector.select(left):
                    raise Unavailable()
                chunk = os.read(proc.stdout.fileno(), 65536)
                if not chunk:
                    break
                out += chunk
                if len(out) > limit:
                    raise Unavailable()
        if proc.wait(max(0.1, deadline - time.monotonic())) != 0:
            raise Unavailable()
    except subprocess.TimeoutExpired:
        raise Unavailable()
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        proc.stdout.close()
    return out
