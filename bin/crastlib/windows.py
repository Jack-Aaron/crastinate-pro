"""Per-user Windows desktop integration. No shell interpolation of task text."""
import base64
import ctypes
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import xml.etree.ElementTree as ET

from .platforms import data_dir, isolated
from . import reminders

launch = None  # Deliver synchronously. Protocol activation runs out of process.

# Windows PowerShell 5.1 provides the system WinRT projection. Pass only fixed
# code on the command line, with base64 UTF-8 JSON on stdin (any OEM code page).
TRANSPORT = r"""
$ErrorActionPreference = 'Stop'
try {
    $data = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String([Console]::In.ReadToEnd())) | ConvertFrom-Json
    $manager = [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType=WindowsRuntime]
    $id = 'Crastinate.Pro'
    if ($data.op -eq 'remove') {
        foreach ($tag in $data.tags) { $manager::History.Remove([string]$tag, 'crast', $id) }
    } elseif ($data.op -eq 'clear') {
        $manager::History.Clear($id)
    } else {
        $xml = [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType=WindowsRuntime]::new()
        $xml.LoadXml($data.xml)
        $toast = [Windows.UI.Notifications.ToastNotification, Windows.UI.Notifications, ContentType=WindowsRuntime]::new($xml)
        $toast.Tag = $data.tag
        $toast.Group = 'crast'
        if ($data.op -eq 'validate') { exit 0 }
        $notifier = $manager::CreateToastNotifier($id)
        if ($notifier.Setting.ToString() -ne 'Enabled') { throw $notifier.Setting }
        $notifier.Show($toast)
    }
} catch { [Console]::Error.WriteLine($_.Exception.Message); exit 1 }
"""


def transport(op, **fields):
    if isolated() and op != "validate":
        raise RuntimeError("Desktop access disabled in isolation.")
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    payload = json.dumps(dict(op=op, **fields), ensure_ascii=False).encode()
    try:
        result = subprocess.run([powershell, "-NoProfile", "-NonInteractive", "-Command", TRANSPORT],
                                input=base64.b64encode(payload), capture_output=True, timeout=10,
                                creationflags=subprocess.CREATE_NO_WINDOW)
    except subprocess.TimeoutExpired:
        raise RuntimeError("Toast request timed out.")
    if result.returncode:
        raise RuntimeError("Windows toast failed: " + result.stderr.decode(errors="replace").strip())


def toast_xml(title, body, url=None):
    root = ET.Element("toast")
    if url:
        root.attrib.update(launch=url + "details", activationType="protocol")
    binding = ET.SubElement(ET.SubElement(root, "visual"), "binding", template="ToastGeneric")
    for text in (title, body):
        ET.SubElement(binding, "text").text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", text[:1000])
    if url:
        actions = ET.SubElement(root, "actions")
        for action, label in (("details", "deets"), ("snooze", "snooze"), ("done", "noice")):
            ET.SubElement(actions, "action", content=label, activationType="protocol",
                          arguments=url + action)
    return ET.tostring(root, encoding="unicode")


def ticket(rid):
    return data_dir() / f"toast-{rid}.json"


def show(generation, title, body):
    rid = generation[0]
    token = secrets.token_hex(16)
    url = f"crastinate-pro://toast/{rid}/{token}/"
    path = ticket(rid)
    path.write_text(json.dumps([token, *generation]), encoding="ascii")
    try:
        transport("show", tag=f"{rid:x}", xml=toast_xml(title, body, url))
    except Exception:
        path.unlink(missing_ok=True)
        raise


def activate(db, uri):
    # A URI can originate outside Action Center. Require a live unpredictable
    # ticket plus the current database generation, even after a dialog returns.
    match = re.fullmatch(r"crastinate-pro://toast/([1-9][0-9]{0,18})/([0-9a-f]{32})/(details|done|snooze)", uri)
    if not match:
        return
    rid, token, action = match.groups()
    path = ticket(int(rid))

    def read():
        try:
            return json.loads(path.read_text(encoding="ascii"))
        except (FileNotFoundError, ValueError):
            return None

    record = read()
    if isinstance(record, list) and len(record) == 4 and record[:2] == [token, int(rid)]:
        reminders.respond(db, tuple(record[1:]), action, sys.modules[__name__], lambda: read() == record)


def cancel(ids):
    tags = []
    for rid in ids:
        path = ticket(rid)
        if path.exists():
            path.unlink()
            tags.append(f"{rid:x}")
    if tags:
        try:
            transport("remove", tags=tags)
        except (RuntimeError, OSError) as exc:
            print(f"Warning: toast action disabled but removal failed: {exc}", file=sys.stderr)


def acknowledge(rid):
    cancel([rid])


def briefing(title, body):
    transport("show", tag="briefing", xml=toast_xml(title, body))


def details(slot, body):
    ctypes.windll.user32.MessageBoxW(None, body, f"Crastinate Pro #{slot}", 0x40)


def ask_snooze(slot):
    from tkinter import simpledialog
    return simpledialog.askstring(f"Snooze Crastinate Pro #{slot}",
                                  "Snooze for (10m, 30m, 1h, tomorrow morning, or custom):",
                                  initialvalue="10m")


def snoozed(slot, when):
    transport("show", tag="snoozed", xml=toast_xml(f"Crastinate Pro #{slot} snoozed", f"Until {when}"))


def ready():
    # WTSConnectState == WTSActive, and the interactive input desktop is
    # Default. A locked or secure desktop is inaccessible or has another name.
    user = ctypes.windll.user32
    wts = ctypes.windll.wtsapi32
    buffer = ctypes.c_void_p()
    size = ctypes.c_ulong()
    if not wts.WTSQuerySessionInformationW(None, -1, 8, ctypes.byref(buffer), ctypes.byref(size)):
        return False
    try:
        if ctypes.c_int.from_address(buffer.value).value != 0:
            return False
    finally:
        wts.WTSFreeMemory(buffer)
    user.OpenInputDesktop.restype = ctypes.c_void_p
    handle = ctypes.c_void_p(user.OpenInputDesktop(0, False, 1))
    if not handle:
        return False
    try:
        name = ctypes.create_unicode_buffer(256)
        return bool(user.GetUserObjectInformationW(handle, 2, name, ctypes.sizeof(name),
                                                   ctypes.byref(size)) and name.value.lower() == "default")
    finally:
        user.CloseDesktop(handle)


def recent_input():
    info = (ctypes.c_ulong * 2)(8, 0)
    if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return (ctypes.windll.kernel32.GetTickCount() - info[1]) % 2**32 <= 120000
    return False
