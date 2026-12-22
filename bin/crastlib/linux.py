"""systemd, logind, freedesktop notifications and GNOME dialogs."""
import html
import os
from pathlib import Path
import select
import subprocess
import sys

BIN = Path(__file__).resolve().parents[1]
QUIET = dict(stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def output(*cmd):
    try:
        return subprocess.check_output(cmd, text=True, timeout=5, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def ready():
    for line in output("loginctl", "list-sessions", "--no-legend", "--no-pager").splitlines():
        fields = line.split()
        if len(fields) < 2 or fields[1] != str(os.getuid()):
            continue

        def prop(key):
            return output("loginctl", "show-session", fields[0], "-p", key, "--value")

        if prop("Type") in ("wayland", "x11") and prop("Active") == "yes" and prop("LockedHint") == "no":
            return True
    return False


def recent_input():
    if "GNOME" not in os.getenv("XDG_CURRENT_DESKTOP", ""):
        return False
    idle = output("busctl", "--user", "call", "org.gnome.Mutter.IdleMonitor",
                  "/org/gnome/Mutter/IdleMonitor/Core", "org.gnome.Mutter.IdleMonitor",
                  "GetIdletime").removeprefix("t ")
    return idle.isdecimal() and int(idle) <= 120000


def launch(rid):
    if not subprocess.run(["systemctl", "--user", "cat", "crast-notify@.service"], **QUIET).returncode:
        subprocess.run(["systemctl", "--user", "start", "--no-block", f"crast-notify@{rid}.service"])
    else:
        subprocess.Popen([BIN / "crast", "_notify", str(rid)], **QUIET)


def cancel(ids):
    try:
        subprocess.run(["systemctl", "--user", "stop", *[f"crast-notify@{i}.service" for i in ids]],
                       timeout=5, **QUIET)
    except (OSError, subprocess.TimeoutExpired):
        pass


def show(generation, title, body):
    urgency = "critical" if title.startswith("MISSED") else "normal"
    proc = subprocess.Popen([sys.executable, BIN / "crast-local", "-", "desktop-notify",
                             urgency, title, body], stdout=subprocess.PIPE, text=True)
    identifier = proc.stdout.readline().strip() if select.select([proc.stdout], [], [], 15)[0] else ""
    if not identifier.isdecimal() or not int(identifier):
        with proc:
            proc.kill()
        raise RuntimeError("Notification server did not respond.")

    def wait():
        with proc:
            return proc.stdout.readline().strip()
    return wait


def acknowledge(rid):
    # The D-Bus action already closed this notification.
    pass


def details(slot, body):
    subprocess.run(["zenity", "--text-info", f"--title=Crastinate Pro #{slot}",
                    "--width=520", "--height=300"], input=body, text=True, **QUIET)


def ask_snooze(slot):
    choices = {"10 minutes": "10m", "30 minutes": "30m", "1 hour": "1h", "2 hours": "2h",
               "Tomorrow morning": "tomorrow morning"}
    result = subprocess.run(["zenity", "--list", f"--title=Snooze Crastinate Pro #{slot}",
                             "--text=Snooze for:", "--column=Duration", *choices, "Custom...",
                             "--width=350", "--height=360"], capture_output=True, text=True)
    choice = result.stdout.strip()
    if choice == "Custom...":
        return subprocess.run(["zenity", "--entry", f"--title=Custom snooze #{slot}",
                               "--text=Examples: 45m, 3h, tomorrow 9am"],
                              capture_output=True, text=True).stdout.strip()
    return choices.get(choice)


def snooze_error():
    subprocess.run(["zenity", "--error",
                    "--text=Could not snooze: invalid time or reminder changed."], **QUIET)


def snoozed(slot, when):
    output("notify-send", "--app-name=Crastinate Pro", "--icon=appointment-soon",
           f"Crastinate Pro #{slot} snoozed", f"Until {when}")


def briefing(title, body):
    identifier = output("notify-send", "--app-name=Crastinate Pro", "--icon=appointment-soon",
                        "--urgency=normal", "--print-id", title, html.escape(body, quote=False))
    if not identifier.isdecimal() or not int(identifier):
        raise RuntimeError("Briefing failed. Will retry.")
