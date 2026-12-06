#!/usr/bin/env python3
"""Collect dated Green Tennis grids for the user-selected calendar window."""

import argparse
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import subprocess
import sys
import time

from collect_green import (
    SHANGHAI,
    VENUE_ID,
    capture,
    display_snapshot,
    monitor_environment,
    publish,
)


FRESH_CAPTURE = timedelta(minutes=10)
RETAINED_CAPTURE = timedelta(minutes=35)
MAX_GRID_SNAPSHOT_BYTES = 256 * 1024
PERIODS = (("E", 360, 420), ("L", 1080, 1200))


def iso_date(value):
    """Parse only canonical ISO calendar dates for the explicit live check."""
    try:
        parsed = date.fromisoformat(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("--date must be YYYY-MM-DD") from error
    if parsed.isoformat() != value:
        raise argparse.ArgumentTypeError("--date must be YYYY-MM-DD")
    return parsed.isoformat()


def parse_captured_at(value):
    if not isinstance(value, str):
        return None
    try:
        captured_at = datetime.fromisoformat(value)
    except ValueError:
        return None
    return captured_at if captured_at.tzinfo is not None else None


def rolling_days(now):
    """Return Shanghai today through the second Sunday, inclusive."""
    last_offset = 13 - now.weekday()
    return [(now + timedelta(days=offset)).isoformat() for offset in range(last_offset + 1)]


def eligible_profiles(day, now):
    """Legacy profiles whose start time has not passed."""
    today = now.date().isoformat()
    if day < today:
        return ()
    if day > today:
        return PERIODS
    minute = now.hour * 60 + now.minute
    return tuple(profile for profile in PERIODS if profile[1] > minute)


def capture_batches(days):
    """Reuse checked WeChat navigation across at most two consecutive dates."""
    for index in range(0, len(days), 2):
        yield days[index:index + 2]


def _valid_slot(slot):
    """Return a bounded reading and retain a verified price when present."""
    if not isinstance(slot, dict):
        return None
    start, end = slot.get("start"), slot.get("end")
    if (not isinstance(start, int) or isinstance(start, bool) or
            not isinstance(end, int) or isinstance(end, bool) or
            not 0 <= start < end <= 1440):
        return None
    if slot.get("status") not in ("available", "sold", "unknown"):
        return None
    court = slot.get("court")
    if not isinstance(court, str) or not court.strip():
        return None
    if not isinstance(slot.get("stable"), bool):
        return None
    reading = {"start": start, "end": end, "court": court, "stable": slot["stable"],
               "status": slot["status"]}
    price = slot.get("price_fen")
    if reading["stable"] and reading["status"] == "available" and type(price) is int and 0 <= price <= 1_000_000:
        reading["price_fen"] = price
    return reading


def _merged_available_minutes(slots, start, end):
    """Merge available spans per court without inventing continuity across courts."""
    by_court = {}
    for raw in slots:
        slot = _valid_slot(raw)
        if slot is None or not slot["stable"] or slot["status"] != "available":
            continue
        left, right = max(start, slot["start"]), min(end, slot["end"])
        if left < right:
            by_court.setdefault(slot["court"], []).append((left, right))

    merged = {}
    for court, spans in by_court.items():
        joined = []
        for left, right in sorted(spans):
            if joined and left <= joined[-1][1]:
                joined[-1] = (joined[-1][0], max(joined[-1][1], right))
            else:
                joined.append((left, right))
        merged[court] = joined
    return merged


def _has_complete_stable_inventory(observation, venue, start, end):
    """Prove an empty window only from a complete, named stable inventory."""
    if observation.get("coverage") != "complete":
        return False
    inventory = venue.get("inventory_court_ids")
    if (not isinstance(inventory, list) or not inventory or
            not all(isinstance(court, str) and court for court in inventory) or
            len(set(inventory)) != len(inventory)):
        return False

    by_court = {court: [] for court in inventory}
    for raw in observation.get("slots", []):
        slot = _valid_slot(raw)
        if slot is None or not slot["stable"] or slot["court"] not in by_court:
            continue
        left, right = max(start, slot["start"]), min(end, slot["end"])
        if left < right:
            by_court[slot["court"]].append((left, right, slot["status"]))

    # Every named court must have a continuous, non-unknown reading.  This is
    # deliberately stronger than day-level coverage: missing court identity is
    # not evidence that no court is available.
    for readings in by_court.values():
        cursor = start
        for left, right, status in sorted(readings):
            if left > cursor or status != "sold":
                return False
            cursor = max(cursor, right)
        if cursor < end:
            return False
    return True


def _green_venue(snapshot):
    if not isinstance(snapshot, dict) or snapshot.get("source") != "live":
        return {}
    venues = snapshot.get("venues")
    if not isinstance(venues, list):
        return {}
    return next((venue for venue in venues if isinstance(venue, dict)
                 and venue.get("id") == VENUE_ID and isinstance(venue.get("days"), dict)), {})


def calendar_observation(snapshot, day, period, start, end, now, *, freshness=FRESH_CAPTURE):
    """Classify one live dated view; return None when it carries no usable evidence."""
    venue = _green_venue(snapshot)
    observation = venue.get("days", {}).get(day)
    if not isinstance(observation, dict) or observation.get("coverage") not in ("complete", "partial"):
        return None
    captured_at = parse_captured_at(observation.get("captured_at"))
    if captured_at is None or captured_at > now or now - captured_at > freshness:
        return None

    slots = observation.get("slots")
    if not isinstance(slots, list):
        return None
    bounded = [slot for slot in slots if (valid := _valid_slot(slot)) is not None
               and max(start, valid["start"]) < min(end, valid["end"])]
    if not bounded:
        return None

    available = _merged_available_minutes(bounded, start, end)
    if any(left <= start and right >= end for spans in available.values() for left, right in spans):
        state = "F"
    elif any(right - left >= 60 for spans in available.values() for left, right in spans):
        state = "H"
    elif _has_complete_stable_inventory(observation, venue, start, end):
        state = "N"
    else:
        state = "U"
    return {"period": period, "date": day, "state": state, "captured_at": captured_at.isoformat()}


def grid_snapshot_path(calendar_path):
    return Path(calendar_path).with_name("calendar-grids.json")


def _inventory_court_ids(venue):
    court_ids = venue.get("inventory_court_ids")
    if (isinstance(court_ids, list) and court_ids
            and all(isinstance(court, str) and court.strip() for court in court_ids)
            and len(set(court_ids)) == len(court_ids)):
        return sorted(court_ids)
    return None


def _normalize_grid(observation, now, freshness):
    if not isinstance(observation, dict) or observation.get("coverage") not in ("complete", "partial"):
        return None
    captured_at = parse_captured_at(observation.get("captured_at"))
    if captured_at is None or captured_at > now or now - captured_at > freshness:
        return None
    raw_slots = observation.get("slots")
    if not isinstance(raw_slots, list):
        return None
    slots = [slot for raw in raw_slots if (slot := _valid_slot(raw)) is not None]
    if not slots:
        return None
    return {"coverage": observation["coverage"], "captured_at": captured_at.isoformat(), "slots": slots}


def _retained_grid(path, horizon, now):
    try:
        with path.open("rb") as stream:
            raw = stream.read(MAX_GRID_SNAPSHOT_BYTES + 1)
        venue = _green_venue(json.loads(raw)) if len(raw) <= MAX_GRID_SNAPSHOT_BYTES else {}
    except (OSError, ValueError, RecursionError):
        venue = {}
    days = venue.get("days", {})
    result = {"id": VENUE_ID, "days": {
        day: normalized for day in horizon
        if (normalized := _normalize_grid(days.get(day), now, RETAINED_CAPTURE)) is not None
    }}
    if (inventory := _inventory_court_ids(venue)) is not None:
        result["inventory_court_ids"] = inventory
    return result


def _publish_grid(path, retained, day, observation, inventory, now):
    days = {date: old for date, old in retained["days"].items()
            if now - parse_captured_at(old["captured_at"]) <= RETAINED_CAPTURE}
    previous = days.get(day)
    captured_at = parse_captured_at(observation["captured_at"])
    if previous is not None and parse_captured_at(previous["captured_at"]) >= captured_at:
        return retained
    retained_inventory = retained.get("inventory_court_ids")
    if observation["coverage"] == "complete":
        if inventory is None:
            observation = {**observation, "coverage": "partial"}
        elif retained_inventory != inventory:
            # Never interpret a previous date against a different court inventory.
            days = {date: {**old, "coverage": "partial"} for date, old in days.items()}
            retained_inventory = inventory
    days[day] = observation
    combined = {"id": VENUE_ID, "days": days}
    if retained_inventory is not None:
        combined["inventory_court_ids"] = retained_inventory
    document = {"source": "live", "venues": [combined]}
    if len(json.dumps(document, ensure_ascii=False).encode("utf-8")) > MAX_GRID_SNAPSHOT_BYTES:
        raise ValueError("normalized grid cache exceeds its size limit")
    publish(path, document)
    return combined


def retained_observations(path, days, now):
    """Keep only in-horizon, per-date observations within their safe lifetime."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    observations = document.get("observations") if isinstance(document, dict) else None
    if not isinstance(observations, list):
        return []
    known_periods = {period for period, _, _ in PERIODS}
    allowed_days = set(days)
    retained = {}
    for item in observations:
        if (not isinstance(item, dict) or item.get("period") not in known_periods or
                item.get("date") not in allowed_days):
            continue
        if item.get("state") not in ("F", "H", "N", "U"):
            continue
        captured_at = parse_captured_at(item.get("captured_at"))
        if captured_at is None or captured_at > now or now - captured_at > RETAINED_CAPTURE:
            continue
        record = {"period": item["period"], "date": item["date"], "state": item["state"],
                  "captured_at": captured_at.isoformat()}
        key = (record["date"], record["period"])
        previous = retained.get(key)
        if previous is None or parse_captured_at(previous["captured_at"]) < captured_at:
            retained[key] = record
    return sorted(retained.values(), key=lambda item: (item["date"], item["period"]))


def replace_observation(observations, fresh):
    """Replace just one (date, period) observation, never another date's row."""
    retained = [item for item in observations
                if (item["date"], item["period"]) != (fresh["date"], fresh["period"])]
    retained.append(fresh)
    return {"observations": sorted(retained, key=lambda item: (item["date"], item["period"]))}


def login_required(error):
    """Only a collector's explicit status marker may halt later dates."""
    message = str(error)
    return "TENNIS_SOURCE_STATUS=" in message and "WECHAT_LOGIN_REQUIRED" in message


def monitor_pid(argument):
    if argument is not None:
        return argument
    return int(subprocess.check_output([
        "systemctl", "--user", "show", "tennis-monitor.service", "-p", "MainPID", "--value",
    ], text=True, timeout=5))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--snapshot", type=Path, required=True,
                        help="legacy six-line snapshot.json output path")
    parser.add_argument("--calendar", type=Path, help="calendar.json output path (default: sibling of --snapshot)")
    parser.add_argument("--monitor-pid", type=int)
    parser.add_argument("--timeout", type=int, default=155)
    parser.add_argument("--budget", type=int, default=780, help="total collector budget in seconds")
    parser.add_argument("--date", type=iso_date, help="one explicit in-horizon Shanghai date")
    args = parser.parse_args(argv)
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    if args.budget <= 0:
        parser.error("--budget must be positive")

    now = datetime.now(SHANGHAI)
    horizon = rolling_days(now.date())
    days = horizon
    if args.date is not None:
        if args.date not in days:
            parser.error(f"--date must be within {days[0]} through {days[-1]}")
        days = [args.date]
    if now.hour == 23:
        days = [day for day in days if day != horizon[0]]  # The last hourly window has already started.
    calendar = args.calendar or args.snapshot.with_name("calendar.json")
    grid_path = grid_snapshot_path(calendar)
    if grid_path.resolve() in (calendar.resolve(), args.snapshot.resolve()):
        parser.error("--snapshot and --calendar must differ from the calendar-grids.json cache")
    grid = _retained_grid(grid_path, horizon, now)
    observations = retained_observations(calendar, horizon, now)
    try:
        pid = monitor_pid(args.monitor_pid)
        if pid < 2:
            raise ValueError("Tennis monitor service is inactive")
        monitor = monitor_environment(pid)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"Green calendar unavailable: {error}", file=sys.stderr)
        return 1

    successes = 0
    attempts = 0
    deadline = time.monotonic() + args.budget
    legacy_day = (now.date() + timedelta(days=1)).isoformat()
    for batch in capture_batches(days):
        remaining = deadline - time.monotonic()
        if remaining < 1:
            print("Green calendar budget exhausted", file=sys.stderr)
            break
        attempts += 1
        try:
            timeout = min(args.timeout * len(batch), int(remaining))
            data = capture(args.project, monitor, batch[0], 0, 1440, timeout, day_end=batch[-1])
            venue = _green_venue(data)
            if not venue:
                raise ValueError("collector returned no live Green Tennis grid")
            source_days = venue["days"]
            inventory = _inventory_court_ids(venue)
            for day in batch:
                observed_now = datetime.now(SHANGHAI)
                observation = source_days.get(day, {})
                normalized = _normalize_grid(observation, observed_now, FRESH_CAPTURE)
                if normalized is None:
                    reason = observation.get("reason") if isinstance(observation, dict) else None
                    reason = reason or "no usable source grid"
                    print(f"Green grid {day} unavailable: {str(reason)[:230]}", file=sys.stderr)
                    continue
                grid = _publish_grid(grid_path, grid, day, normalized, inventory, observed_now)
                successes += 1
                fresh = []
                for period, profile_start, profile_end in eligible_profiles(day, observed_now):
                    item = calendar_observation(data, day, period, profile_start, profile_end, observed_now)
                    if item is not None:
                        fresh.append(item)
                        continue
                    reason = observation.get("reason", "no source observation")
                    print(f"Green calendar {day} {period} unavailable: {str(reason)[:230]}", file=sys.stderr)
                if not fresh:
                    continue
                for item in fresh:
                    observations = replace_observation(observations, item)["observations"]
                publish(calendar, {"observations": observations})

                # Preserve the six-line display's existing contract: only
                # tomorrow's verified E slice may replace it, never today's or L.
                if day == legacy_day and any(item["period"] == "E" for item in fresh):
                    try:
                        legacy = display_snapshot(data, day, 360, 420, observed_now)
                        publish(args.snapshot, legacy)
                    except (OSError, ValueError, KeyError, StopIteration, TypeError) as error:
                        print(f"Green legacy snapshot unavailable: {error}", file=sys.stderr)
        except (OSError, ValueError, KeyError, StopIteration, TypeError, subprocess.SubprocessError,
                TimeoutError) as error:
            print(f"Green calendar {' to '.join(batch)} unavailable: {error}", file=sys.stderr)
            if login_required(error):
                break

    if attempts and not successes:
        return 1
    print(json.dumps({"observations": observations}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
