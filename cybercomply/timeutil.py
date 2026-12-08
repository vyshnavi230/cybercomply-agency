"""Time helpers. All timestamps are stored as UTC ISO strings; 'today' follows AGENCY_TZ."""
from datetime import datetime, timedelta, timezone, date

from . import config

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None

UTC = timezone.utc


def tz():
    if ZoneInfo:
        try:
            return ZoneInfo(config.TZ)
        except Exception:
            pass
    return UTC


def now():
    return datetime.now(UTC)


def iso(dt=None):
    return (dt or now()).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse(s):
    if not s:
        return None
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def local_today():
    return now().astimezone(tz()).date()


def day_bounds(d: date):
    start = datetime(d.year, d.month, d.day, tzinfo=tz())
    return iso(start), iso(start + timedelta(days=1))


def period_bounds(period):
    """'today' -> local midnight..midnight, 'week' -> Monday 00:00 local .. tomorrow."""
    today = local_today()
    if period == "week":
        monday = today - timedelta(days=today.weekday())
        return day_bounds(monday)[0], day_bounds(today)[1]
    return day_bounds(today)


def local_str(s, fmt="%d %b %Y, %H:%M"):
    dt = parse(s)
    return dt.astimezone(tz()).strftime(fmt) if dt else ""


def minutes_between(a, b):
    da, db_ = parse(a), parse(b)
    if not da or not db_:
        return None
    return round((db_ - da).total_seconds() / 60, 1)
