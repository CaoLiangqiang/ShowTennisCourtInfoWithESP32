"""Encode nearby venue results from verified dated grids."""

from datetime import datetime
import json
from math import asin, cos, isfinite, radians, sin, sqrt
from pathlib import Path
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
    _inventory_court_ids,
    _normalize_grid,
    grid_snapshot_path,
    rolling_days,
)
from collect_green import VENUE_ID


REGISTRY_PATH = Path(__file__).with_name("nearby_jinqiao.json")
MAX_REGISTRY_BYTES = 16 * 1024
VENUE_CODES = ("GREEN", "SECOND", "THIRD")
NEARBY_PROTOCOLS = {5: ("TENNIS_NEAR1", VENUE_CODES[:2]), 6: ("TENNIS_NEAR2", VENUE_CODES)}
RADIUS_KM = 10


def parse_nearby_header(value):
    match = re.fullmatch(r"[56],([0-9]{4}-[0-9]{2}-[0-9]{2}),([0-9]{2}),([0-9]{2})", value)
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


def _coordinates(data):
    if not isinstance(data, dict):
        raise CalendarUnavailable("nearby coordinates are missing")
    longitude, latitude = data.get("longitude"), data.get("latitude")
    for value, limit in ((longitude, 180), (latitude, 90)):
        if type(value) not in (int, float) or not -limit <= value <= limit or not isfinite(value):
            raise CalendarUnavailable("invalid nearby coordinates")
    return longitude, latitude


def _distance_km(center, venue):
    longitude_a, latitude_a = map(radians, center)
    longitude_b, latitude_b = map(radians, venue)
    square = (sin((latitude_b - latitude_a) / 2) ** 2
              + cos(latitude_a) * cos(latitude_b) * sin((longitude_b - longitude_a) / 2) ** 2)
    return 6371.0088 * 2 * asin(sqrt(min(1, square)))


def _load_registry(path, codes):
    try:
        registry = json.loads(read_bounded(path, MAX_REGISTRY_BYTES))
    except (OSError, ValueError, RecursionError) as error:
        raise CalendarUnavailable("nearby registry cannot be read") from error
    if not isinstance(registry, dict) or registry.get("radius_km") != RADIUS_KM:
        raise CalendarUnavailable("nearby registry requires a 10 km radius")
    center = _coordinates(registry.get("center"))
    entries = registry.get("venues")
    if not isinstance(entries, list) or not len(codes) <= len(entries) <= len(VENUE_CODES):
        raise CalendarUnavailable("nearby registry is missing required venues")
    enrolled = {}
    seen_codes = set()
    ids = set()
    for entry in entries:
        code = entry.get("code") if isinstance(entry, dict) else None
        if code not in VENUE_CODES or code in seen_codes:
            raise CalendarUnavailable("invalid nearby venue code")
        seen_codes.add(code)
        if code not in codes:
            continue
        position = _coordinates(entry)
        venue_id, name = entry.get("id"), entry.get("name")
        if (not isinstance(venue_id, str) or not venue_id.strip() or venue_id in ids
                or (code == "GREEN" and venue_id != VENUE_ID)):
            raise CalendarUnavailable("invalid nearby venue id")
        if (not isinstance(name, str) or not name.strip() or not name.isprintable()
                or "," in name or len(name.encode("utf-8")) > 48):
            raise CalendarUnavailable("invalid nearby venue name")
        distance = _distance_km(center, position)
        if distance > RADIUS_KM:
            raise CalendarUnavailable("enrolled venue is outside the nearby radius")
        enrolled[code] = venue_id, name, round(distance * 1000)
        ids.add(venue_id)
    if len(enrolled) != len(codes):
        raise CalendarUnavailable("nearby registry is missing required venues")
    return enrolled


def _cached_venue(path, venue_id):
    try:
        data = json.loads(read_bounded(path, MAX_GRID_SNAPSHOT_BYTES))
    except (OSError, ValueError, RecursionError):
        return {}
    if not isinstance(data, dict) or data.get("source") != "live" or not isinstance(data.get("venues"), list):
        return {}
    matches = [venue for venue in data["venues"] if isinstance(venue, dict) and venue.get("id") == venue_id]
    return matches[0] if len(matches) == 1 and isinstance(matches[0].get("days"), dict) else {}


def _hour_readings(slots, start, end):
    """Only exact stable hours prove availability; overlapping contradictions still count."""
    readings = {}
    for slot in slots:
        if not slot["stable"]:
            continue
        left, right = slot["start"], slot["end"]
        exact = left % 60 == 0 and right - left == 60
        for hour in range(max(start, left // 60), min(end, (right + 59) // 60)):
            readings.setdefault(slot["court"], {}).setdefault(hour, set()).add(
                (slot["status"], slot.get("price_fen"), exact),
            )
    return readings


def _summarize(observation, venue, start, end):
    readings = _hour_readings(observation["slots"], start, end)
    complete_prices = []
    has_hour = False
    for hours in readings.values():
        available = {}
        for hour, values in hours.items():
            if {status for status, _, _ in values} != {"available"}:
                continue
            prices = {price for _, price, exact in values if exact}
            if prices:
                available[hour] = next(iter(prices)) if len(prices) == 1 else None
        has_hour = has_hour or bool(available)
        if len(available) == end - start:
            prices = available.values()
            complete_prices.append(sum(prices) if None not in prices else None)
    if complete_prices:
        minimum = min(complete_prices) if None not in complete_prices else None
        return "F", len(complete_prices), minimum
    if has_hour:
        return "H", 0, None
    inventory = _inventory_court_ids(venue)
    if (observation["coverage"] == "complete" and inventory and set(readings) == set(inventory)
            and all(len(hours) == end - start and all(("sold", None, True) in values
                    and {status for status, _, _ in values} == {"sold"} for values in hours.values())
                    for hours in readings.values())):
        return "N", 0, None
    return "U", 0, None


def load_nearby_wire(calendar_path, query, *, now, not_before=None, registry_path=None, version=5):
    """Return results and whether a fresh grid can release login recovery."""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    protocol, codes = NEARBY_PROTOCOLS[version]
    registry = _load_registry(REGISTRY_PATH if registry_path is None else registry_path, codes)
    day, start, end = query
    today = now.astimezone(SHANGHAI).date()
    horizon = rolling_days(today)
    session_start = datetime(day.year, day.month, day.day, start, tzinfo=SHANGHAI)
    selected = day.isoformat() if now < session_start else None
    paths = {
        "GREEN": grid_snapshot_path(calendar_path),
        "SECOND": Path(calendar_path).with_name("nearby-second-grids.json"),
        "THIRD": Path(calendar_path).with_name("nearby-third-grids.json"),
    }
    body = [f"{protocol}\n{day.isoformat()},{start:02d},{end:02d}\n"]
    fresh_grid = False
    for code in codes:
        venue_id, name, distance_m = registry[code]
        venue = _cached_venue(paths[code], venue_id)
        state, count, price, timestamp = "U", 0, None, "-"
        for candidate in horizon:
            if fresh_grid and candidate != selected:
                continue
            observation = _normalize_grid(venue.get("days", {}).get(candidate), now, FRESH_FOR)
            if observation is None:
                continue
            captured_at = parse_captured_at(observation["captured_at"])
            if not_before is not None and captured_at < not_before:
                continue
            fresh_grid = True
            if candidate == selected:
                state, count, price = _summarize(observation, venue, start, end)
                if state != "U":
                    timestamp = captured_at.astimezone(SHANGHAI).strftime("%Y-%m-%d %H:%M:%S")
                break
        body.append(f"{code},{name},{distance_m},{state},{count},{price if price is not None else '-'},{timestamp}\n")
    wire = "".join(body).encode("utf-8")
    if len(wire) > MAX_RESPONSE_BYTES:
        raise CalendarUnavailable("nearby results exceed the display capacity")
    return wire, fresh_grid
