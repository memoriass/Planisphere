"""Local calendar windows for automatic metadata work; persisted jobs carry UTC deadlines."""
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from flask import abort

from database.models import now


def default_schedule():
    return {"mode": "anytime", "timezone": "Asia/Taipei", "start": None,
            "end": None, "weekdays": []}


def clock(value):
    if not isinstance(value, str) or len(value) != 5 or value[2] != ":":
        return None
    try:
        hour, minute = int(value[:2]), int(value[3:])
    except ValueError:
        return None
    if not 0 <= hour < 24 or not 0 <= minute < 60 or f"{hour:02d}:{minute:02d}" != value:
        return None
    return time(hour, minute)


def validate(schedule):
    if not isinstance(schedule, dict) or set(schedule) != {"mode", "timezone", "start", "end", "weekdays"}:
        abort(400, description="运行时间格式无效。")
    mode, zone, days = schedule["mode"], schedule["timezone"], schedule["weekdays"]
    if mode not in ("anytime", "daily", "weekly") or not isinstance(zone, str) or not 1 <= len(zone) <= 64:
        abort(400, description="运行模式或时区无效。")
    try:
        ZoneInfo(zone)
    except (ZoneInfoNotFoundError, ValueError):
        abort(400, description="时区不存在。")
    if not isinstance(days, list) or len(days) > 7 or any(
            type(day) is not int or not 1 <= day <= 7 for day in days) or len(set(days)) != len(days):
        abort(400, description="每周日期无效。")
    if mode == "anytime":
        if schedule["start"] is not None or schedule["end"] is not None or days:
            abort(400, description="随时运行不需要时段。")
    elif (clock(schedule["start"]) is None or clock(schedule["end"]) is None or
          schedule["start"] == schedule["end"] or bool(days) != (mode == "weekly")):
        abort(400, description="请填写有效的运行时段与每周日期。")


def window(schedule, moment=None):
    """Return (open, next start in UTC); a cross-midnight interval belongs to its start day."""
    moment = moment or now()
    if schedule["mode"] == "anytime":
        return True, moment
    local = moment.astimezone(ZoneInfo(schedule["timezone"]))
    start_clock, end_clock = clock(schedule["start"]), clock(schedule["end"])
    upcoming = []
    for offset in range(-1, 9):
        day = local.date() + timedelta(days=offset)
        if schedule["mode"] == "weekly" and day.isoweekday() not in schedule["weekdays"]:
            continue
        begins = datetime.combine(day, start_clock, local.tzinfo)
        ends = datetime.combine(day + timedelta(days=end_clock <= start_clock), end_clock, local.tzinfo)
        if begins <= local < ends:
            return True, moment
        if begins > local:
            upcoming.append(begins.astimezone(timezone.utc))
    return False, min(upcoming)


def next_execution(schedule, earliest=None, moment=None):
    moment = moment or now()
    candidate = max(moment, earliest) if earliest else moment
    opened, next_at = window(schedule, candidate)
    return candidate if opened else next_at
