"""Host integration used by shared operations."""
import os
from contextlib import contextmanager
from pathlib import Path
import shlex
import sys


def isolated():
    return os.environ.get("CRAST_DEV_ISOLATED") == "1"


def data_dir():
    if isolated() and os.environ.get("CRAST_TEST_DIR"):
        return Path(os.environ["CRAST_TEST_DIR"])
    if sys.platform == "win32":
        if isolated():
            raise ValueError("Set CRAST_TEST_DIR for isolated Windows runs.")
        root = os.environ.get("LOCALAPPDATA")
        if not root:
            raise ValueError("LOCALAPPDATA is unavailable.")
        return Path(root) / "Crastinate Pro"
    if sys.platform.startswith("linux"):
        return Path.home() / ".local/share/crast"
    raise ValueError("This platform is not supported.")


def desktop():
    if sys.platform == "win32":
        from . import windows
        return windows
    from . import linux
    return linux


def stop_notifications(ids):
    if ids and not isolated():
        desktop().cancel(ids)


@contextmanager
def notification_gate(db):
    # Serialize delivery with cancellation. Never hold this over a user prompt.
    path = Path(db.execute("PRAGMA database_list").fetchone()[2]).parent / "notification-gate.lock"
    with path.open("a+b") as lock:
        if sys.platform == "win32":
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)
        yield  # Closing the file releases either lock.


def color_enabled():
    if not sys.stdout.isatty() or "NO_COLOR" in os.environ:
        return False
    if sys.platform != "win32":
        return os.environ.get("TERM", "dumb") != "dumb"
    import ctypes
    import msvcrt
    kernel = ctypes.windll.kernel32
    handle = ctypes.c_void_p(msvcrt.get_osfhandle(sys.stdout.fileno()))
    mode = ctypes.c_ulong()
    return (os.environ.get("TERM") != "dumb"
            and kernel.GetConsoleMode(handle, ctypes.byref(mode))
            and kernel.SetConsoleMode(handle, mode.value | 4))


def editor_command():
    value = os.getenv("VISUAL") or os.getenv("EDITOR")
    if sys.platform != "win32":
        return shlex.split(value or "nano")
    if not value:
        return [str(Path(os.environ["SystemRoot"]) / "System32/notepad.exe")]
    import ctypes
    split = ctypes.windll.shell32.CommandLineToArgvW
    split.restype = ctypes.POINTER(ctypes.c_wchar_p)
    count = ctypes.c_int()
    argv = split(value.strip(), ctypes.byref(count))
    if not argv:
        raise ValueError("Invalid editor command.")
    try:
        return argv[:count.value]
    finally:
        ctypes.windll.kernel32.LocalFree(argv)
