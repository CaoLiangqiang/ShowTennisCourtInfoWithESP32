"""Encode Green court details from the existing dated calendar cache."""

from datetime import datetime
import json
import re

from calendar_snapshot import (
    CalendarUnavailable,
    FRESH_FOR,
    MAX_RESPONSE_BYTES,
    SHANGHAI,
    parse_captured_at,
    parse_date,
    read_bounded,
)
from collect_calendar import (
    MAX_GRID_SNAPSHOT_BYTES,
    _green_venue,
    _normalize_grid,
    grid_snapshot_path,
    rolling_days,
)


COURT_CODES = {"室外01": "OUT01", "室外02": "OUT02", "室外03": "OUT03"}
MAX_DETAIL_ROWS = 36


def parse_detail_header(value, *, timetable=False):
    version = "4" if timetable else "3"
    match = re.fullmatch(rf"{version},([0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}),([0-9]{{2}}),([0-9]{{2}})", value)
    if match is None:
        return None
    day, start, end = match.groups()
    start, end = int(start), int(end)
    if not 0 <= start < end <= 24:
        return None
    try:
        return parse_date(day), start, end
    except CalendarUnavailable:
        return None


def detail_header(detail, captured_at=None, *, timetable=False):
    day, start, end = detail
    protocol = "TENNIS_DAY1" if timetable else "TENNIS_DETAIL1"
    timestamp = "-" if captured_at is None else captured_at.astimezone(SHANGHAI).strftime("%Y-%m-%d %H:%M:%S")
    return f"{protocol}\n{day.isoformat()},{start:02d},{end:02d},{timestamp}\n".encode("ascii")


def _hour_evidence(slots, start_hour, end_hour):
    evidence = {}
    for slot in slots:
        court = COURT_CODES.get(slot["court"])
        start, end = slot["start"], slot["end"]
        if (court is None or not slot["stable"] or start % 60 or end - start != 60
                or not start_hour <= start // 60 < end_hour):
            continue
        evidence.setdefault((court, start // 60), set()).add((slot["status"], slot.get("price_fen")))
    return evidence


def _available_spans(slots, start_hour, end_hour):
    spans = []
    for (court, hour), readings in sorted(_hour_evidence(slots, start_hour, end_hour).items()):
        if any(status != "available" for status, _ in readings):
            continue
        # Distinct readings can agree on availability while disagreeing on price.
        price = next(iter(readings))[1] if len(readings) == 1 else None
        if spans and spans[-1][0] == court and spans[-1][2] == hour:
            _, first, _, subtotal = spans[-1]
            total = subtotal + price if subtotal is not None and price is not None else None
            spans[-1] = (court, first, hour + 1, total)
        else:
            spans.append((court, hour, hour + 1, price))
    return sorted(spans, key=lambda row: (row[1], row[0]))


def _hour_value(readings):
    statuses = {status for status, _ in readings}
    if statuses == {"sold"}:
        return "X"
    if statuses != {"available"}:
        return "-"
    price = next(iter(readings))[1] if len(readings) == 1 else None
    return str(price) if price is not None else "A"


def _timetable_rows(slots, first_hour):
    evidence = _hour_evidence(slots, 0, 24)
    for court in sorted({court for court, _ in evidence}):
        values = ("-" if hour < first_hour else _hour_value(evidence.get((court, hour), ()))
                  for hour in range(24))
        yield f"{court},{','.join(values)}\n".encode("ascii")


def load_detail_wire(calendar_path, detail, *, now, not_before=None, timetable=False):
    """Return the selected day's details and whether the grid permits recovery."""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    try:
        cache = json.loads(read_bounded(grid_snapshot_path(calendar_path), MAX_GRID_SNAPSHOT_BYTES))
    except (OSError, ValueError, RecursionError) as error:
        raise CalendarUnavailable("calendar grid cannot be read") from error
    venue = _green_venue(cache)
    if not venue:
        raise CalendarUnavailable("calendar grid must contain verified Green observations")

    local_now = now.astimezone(SHANGHAI)
    today = local_now.date()
    day, start, end = detail
    session_start = datetime(day.year, day.month, day.day, start, tzinfo=SHANGHAI)
    selected = day.isoformat() if timetable or now < session_start else None
    fresh_grid = False
    body = detail_header(detail, timetable=timetable)
    for candidate in rolling_days(today):
        if fresh_grid and candidate != selected:
            continue
        observation = _normalize_grid(venue["days"].get(candidate), now, FRESH_FOR)
        if observation is None:
            continue
        captured = parse_captured_at(observation["captured_at"])
        if not_before is not None and captured < not_before:
            continue
        fresh_grid = True
        if candidate == selected:
            if timetable:
                first_hour = local_now.hour + 1 if day == today else 0
                rows = b"".join(_timetable_rows(observation["slots"], first_hour))
            else:
                spans = _available_spans(observation["slots"], start, end)
                if len(spans) > MAX_DETAIL_ROWS:
                    raise CalendarUnavailable("court detail exceeds the display capacity")
                rows = b"".join(
                    f"{court},{first:02d},{last:02d},{price if price is not None else '-'}\n".encode("ascii")
                    for court, first, last, price in spans
                )
            body = detail_header(detail, captured, timetable=timetable) + rows
            if len(body) > MAX_RESPONSE_BYTES:
                raise CalendarUnavailable("court detail exceeds the display capacity")
            break
    return body, fresh_grid
