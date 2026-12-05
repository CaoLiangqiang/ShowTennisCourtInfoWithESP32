"""Validate and encode the optional Tennis calendar snapshots."""

from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import re


MAX_CALENDAR_BYTES = 16 * 1024
MAX_RESPONSE_BYTES = 899
FRESH_FOR = timedelta(minutes=35)
SHANGHAI = timezone(timedelta(hours=8))
PERIODS = ("E", "L")
PERIOD_START_HOURS = {"E": 6, "L": 18}
STATES = ("F", "H", "N", "U")


class CalendarUnavailable(ValueError):
    """Raised when the locally published calendar cannot be trusted."""


def read_bounded(path, limit=MAX_CALENDAR_BYTES):
    with Path(path).open("rb") as source:
        data = source.read(limit + 1)
    if len(data) > limit:
        raise CalendarUnavailable("calendar input exceeds its size limit")
    return data


def parse_captured_at(value):
    if not isinstance(value, str):
        raise CalendarUnavailable("captured_at is not an ISO-8601 string")
    try:
        captured_at = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise CalendarUnavailable("captured_at is invalid") from error
    if captured_at.tzinfo is None or captured_at.utcoffset() is None:
        raise CalendarUnavailable("captured_at must include a timezone")
    return captured_at.astimezone(timezone.utc)


def parse_date(value):
    if not isinstance(value, str) or len(value) != 10:
        raise CalendarUnavailable("date must be YYYY-MM-DD")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as error:
        raise CalendarUnavailable("date is invalid") from error
    if parsed.isoformat() != value:
        raise CalendarUnavailable("date must be YYYY-MM-DD")
    return parsed


def calendar_header(now, window=None):
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    local_date = now.astimezone(SHANGHAI).date()
    anchor = f"{local_date.isoformat()},{local_date.weekday()}"
    if window is None:
        return f"TENNIS_CAL1\n{anchor}\n".encode("ascii"), local_date
    start_hour, end_hour = window
    return f"TENNIS_CAL2\n{anchor},{start_hour:02d},{end_hour:02d}\n".encode("ascii"), local_date


def parse_window_header(value):
    match = re.fullmatch(r"2,([0-9]{2}),([0-9]{2})", value)
    if match is None:
        return None
    start_hour, end_hour = map(int, match.groups())
    return (start_hour, end_hour) if 0 <= start_hour < end_hour <= 24 else None


def load_window_calendar_wire(calendar_path, window, *, now, not_before=None):
    """Return CAL2 and whether the cached grid can release login recovery."""
    from collect_calendar import (
        MAX_GRID_SNAPSHOT_BYTES,
        calendar_observation,
        grid_snapshot_path,
        rolling_days,
    )

    header, start_date = calendar_header(now, window)
    try:
        data = json.loads(read_bounded(grid_snapshot_path(calendar_path), MAX_GRID_SNAPSHOT_BYTES))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, RecursionError) as error:
        raise CalendarUnavailable("calendar grid cannot be read") from error
    if not isinstance(data, dict) or data.get("source") != "live" or not isinstance(data.get("venues"), list):
        raise CalendarUnavailable("calendar grid must contain verified venue observations")

    start_hour, end_hour = window
    start_min, end_min = start_hour * 60, end_hour * 60
    session_start = datetime(start_date.year, start_date.month, start_date.day, start_hour, tzinfo=SHANGHAI)
    body = bytearray(header)
    fresh_grid = False
    for offset, day in enumerate(rolling_days(start_date)):
        selected = None
        if offset > 0 or now < session_start:
            selected = calendar_observation(data, day, None, start_min, end_min, now, freshness=FRESH_FOR)
        evidence = selected
        # Recovery resumes once a fresh grid exists, even if it contains no
        # observations in the chosen hours. Those cells should stay empty.
        if evidence is None and not fresh_grid:
            evidence = calendar_observation(data, day, None, 0, 1440, now, freshness=FRESH_FOR)
        if evidence is None:
            continue
        captured = parse_captured_at(evidence["captured_at"])
        if not_before is not None and captured < not_before:
            continue
        fresh_grid = True
        if selected is None:
            continue
        captured_local = captured.astimezone(SHANGHAI).strftime("%Y-%m-%d %H:%M:%S")
        row = f"{offset},{selected['state']},{captured_local}\n".encode("ascii")
        if len(body) + len(row) > MAX_RESPONSE_BYTES:
            break
        body.extend(row)
    return bytes(body), fresh_grid


def load_calendar_wire(path, *, now=None, not_before=None):
    """Return a bounded calendar wire body, omitting untrustworthy observations.

    A valid header with no rows means that no current observation is available;
    it deliberately does not invent an unavailable state for missing periods.
    """
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None or current_time.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    current_time = current_time.astimezone(timezone.utc)
    header, start_date = calendar_header(current_time)
    try:
        document = json.loads(read_bounded(path).decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise CalendarUnavailable("calendar cannot be read") from error
    if not isinstance(document, dict) or not isinstance(document.get("observations"), list):
        raise CalendarUnavailable("calendar must contain observations")

    # The calendar ends on the second Sunday, including today as offset zero.
    last_offset = 13 - start_date.weekday()
    candidates = {}
    duplicates = set()
    for observation in document["observations"]:
        if not isinstance(observation, dict):
            continue
        try:
            period = observation.get("period")
            state = observation.get("state")
            if period not in PERIODS or state not in STATES:
                raise CalendarUnavailable("period or state is invalid")
            observed_date = parse_date(observation.get("date"))
            captured_at = parse_captured_at(observation.get("captured_at"))
        except CalendarUnavailable:
            continue
        offset = (observed_date - start_date).days
        if offset < 0 or offset > last_offset:
            continue
        session_start = datetime(observed_date.year, observed_date.month, observed_date.day,
                                 PERIOD_START_HOURS[period], tzinfo=SHANGHAI)
        if current_time >= session_start.astimezone(timezone.utc):
            continue
        if captured_at > current_time or current_time - captured_at > FRESH_FOR:
            continue
        if not_before is not None and captured_at < not_before:
            continue
        key = (period, observed_date)
        if key in candidates:
            duplicates.add(key)
        else:
            candidates[key] = (offset, state, captured_at)

    rows = []
    for key, candidate in candidates.items():
        if key in duplicates:
            continue
        period, observed_date = key
        offset, state, captured_at = candidate
        captured_local = captured_at.astimezone(SHANGHAI).strftime("%Y-%m-%d %H:%M:%S")
        rows.append((offset, PERIODS.index(period),
                     f"{period},{offset},{state},{captured_local}\n".encode("ascii")))
    rows.sort(key=lambda row: (row[0], row[1]))

    body = bytearray(header)
    for _, _, row in rows:
        if len(body) + len(row) > MAX_RESPONSE_BYTES:
            break
        body.extend(row)
    return bytes(body)
