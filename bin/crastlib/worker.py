"""Windowless Windows entry point. Never forward protocol input to the CLI."""
from contextlib import contextmanager
import ctypes
import os
import sys
import time
import traceback

from . import windows, reminders
from .database import connect
from .platforms import data_dir, isolated


@contextmanager
def exclusive(directory, wait=False):
    import msvcrt
    with (directory / "worker.lock").open("a+b") as handle:
        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK if wait else msvcrt.LK_NBLCK, 1)
        except OSError:
            if wait:
                raise
            yield False
        else:
            yield True


def serve(directory):
    if sys.platform == "win32" and not isolated():
        session = ctypes.c_ulong()
        if not ctypes.windll.kernel32.ProcessIdToSessionId(
            os.getpid(), ctypes.byref(session)
        ):
            raise ctypes.WinError()
        if session.value == 0:
            return

    with exclusive(directory) as acquired:
        if not acquired:
            return
        stop = directory / "worker.stop"
        stop.unlink(missing_ok=True)
        while not stop.exists():
            try:
                if not isolated() and windows.ready():
                    with connect(directory) as db:
                        reminders.tick(db, windows, stopping=stop.exists)
            except Exception:
                traceback.print_exc()
            # Recheck wall time after sleep and clock adjustments.
            for _ in range(60):
                if stop.exists():
                    return
                time.sleep(1)


def stop_worker(directory, uninstall):
    stop = directory / "worker.stop"
    stop.touch()
    with exclusive(directory, wait=True):
        if uninstall and not isolated():
            for path in directory.glob("toast-*.json"):
                if path.stem[6:].isdecimal():
                    path.unlink()
            try:
                windows.transport("clear")
            except (RuntimeError, OSError):
                traceback.print_exc()


def main(args):
    directory = data_dir()
    directory.mkdir(parents=True, exist_ok=True)
    if isolated() and args not in (["stop"], ["uninstall"], ["start"]):
        return 1
    log = directory / "worker.log"
    if args == ["start"] and log.exists() and log.stat().st_size > 256_000:
        try:
            log.replace(log.with_suffix(".old"))
        except PermissionError:
            pass  # Already open in another process.
    with log.open("a", encoding="utf-8", buffering=1) as output:
        sys.stdout = sys.stderr = output
        try:
            if args == ["start"]:
                serve(directory)
            elif args in (["stop"], ["uninstall"]):
                stop_worker(directory, args == ["uninstall"])
            elif len(args) == 2 and args[0] == "activate":
                with connect(directory) as db:
                    windows.activate(db, args[1])
            else:
                return 2
            return 0
        except Exception as exc:
            traceback.print_exc()
            if args[:1] == ["activate"]:
                windows.details("Oops", f"Could not process reminder: {exc}")
            return 1
        finally:
            sys.stdout = sys.stderr = None
