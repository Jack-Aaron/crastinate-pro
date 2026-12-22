"""English local times shared by CLI, desktop actions and clump review."""
import datetime as dt
import re
import subprocess
import sys
import time


class PastTime(ValueError):
    pass


WEEKDAYS = "monday tuesday wednesday thursday friday saturday sunday".split()
CLOCK = re.compile(r"([0-9]{1,2})(?::([0-9]{2})(?::([0-9]{2}))?)?\s*(am|pm)?")
DURATION = re.compile(r"(?:in\s+|\+)?([0-9]+)\s*"
                      r"(m|min|mins|minutes?|h|hr|hrs|hours?|d|days?|weeks?)(?: from now)?")


def clock(spec):
    match = CLOCK.fullmatch(spec)
    if not match:
        raise ValueError("Invalid clock")
    hours, minutes, seconds, suffix = match.groups()
    hour = int(hours)
    if suffix:
        if not 1 <= hour <= 12:
            raise ValueError("Invalid 12-hour time")
        hour = hour % 12 + (12 if suffix == "pm" else 0)
    return dt.time(hour, int(minutes or 0), int(seconds or 0))


def wall_epoch(moment):
    # Reject nonexistent local clock readings. Prefer the first fall-back fold.
    epoch = int(moment.replace(fold=0).timestamp())
    if dt.datetime.fromtimestamp(epoch) != moment:
        raise ValueError("Nonexistent local time")
    return epoch


def portable(spec, now, strict):
    base = dt.datetime.fromtimestamp(now)
    if spec in ("now", "today"):
        return now
    duration = DURATION.fullmatch(spec)
    if duration:
        count, unit = duration.groups()
        count = int(count)
        if unit[0] in "mh":
            return now + count * (60 if unit[0] == "m" else 3600)
        return int((base + dt.timedelta(days=count * (7 if unit[0] == "w" else 1))).timestamp())

    if spec == "tomorrow morning":
        spec = "tomorrow 9am"
    if CLOCK.fullmatch(spec):
        moment = dt.datetime.combine(base.date(), clock(spec))
        if not strict and moment < base:
            moment += dt.timedelta(days=1)
        return wall_epoch(moment)

    match = re.fullmatch(r"(today|tomorrow|(?:next )?[a-z]+|[0-9/-]+)(?:[ t](.+))?", spec)
    if not match:
        raise ValueError("Invalid date")
    day, at = match.groups()
    if day in ("today", "tomorrow"):
        date = base.date() + dt.timedelta(days=int(day == "tomorrow"))
        if not at:
            return int(dt.datetime.combine(date, base.time()).timestamp())
    elif day[0].isalpha():
        name = day.removeprefix("next ")
        weekday = next((i for i, s in enumerate(WEEKDAYS) if name in (s, s[:3])), None)
        if weekday is None:
            raise ValueError("Invalid weekday")
        offset = (weekday - base.weekday()) % 7
        date = base.date() + dt.timedelta(days=offset or (7 if day.startswith("next ") else 0))
    elif "/" in day:
        date = dt.datetime.strptime(day, "%m/%d/%Y").date()
    else:
        date = dt.date.fromisoformat(day)
    return wall_epoch(dt.datetime.combine(date, clock(at) if at else dt.time.min))


def parse_when(text, strict=False, now=None):
    now = int(time.time()) if now is None else now
    spec = " ".join(text.lower().split())
    if not spec:
        raise ValueError("Empty date")
    try:
        epoch = portable(spec, now, strict)
    except (ValueError, OverflowError, OSError) as exc:
        # Preserve the long tail of GNU date expressions for existing users.
        if not sys.platform.startswith("linux"):
            raise ValueError("Invalid date") from exc
        result = subprocess.run(["date", "-d", text, "+%s"], capture_output=True)
        if result.returncode:
            raise ValueError("Invalid date") from exc
        epoch = int(result.stdout)
    if epoch < now or (strict and epoch == now):
        raise PastTime("That time is in the past.")
    try:
        dt.datetime.fromtimestamp(epoch)
    except (ValueError, OverflowError, OSError) as exc:
        raise ValueError("Date out of range") from exc
    return epoch


def formatted(epoch):
    return dt.datetime.fromtimestamp(epoch).strftime("%a %b %d, %Y %H:%M") if epoch else "Whenever"
