import subprocess as sp

from .config import STOP


def log(msg):
    sp.run(["logger", "-t", "dictate-f3", "--", msg])


class Cancelled(Exception):
    pass


def check():
    if STOP.exists():
        raise Cancelled


def run(*argv, data=None):
    return sp.check_output(argv, input=data, stderr=sp.DEVNULL, timeout=5)
