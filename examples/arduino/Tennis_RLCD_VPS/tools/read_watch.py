#!/usr/bin/env python3
"""Project one active Tennis task into a display frame from a read-only database."""

import argparse
from datetime import datetime, timedelta
import json
from pathlib import Path
import sqlite3
import sys
from zoneinfo import ZoneInfo


SHANGHAI = ZoneInfo("Asia/Shanghai")
OPERATOR = "standalone:operator"


def observed_time(value):
    if not value:
        return None
    when = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return when.astimezone(SHANGHAI) if when.tzinfo else None


def latest_frame(db, chat, task_id, now):
    tasks = db.execute(
        "SELECT id, version, rules_json FROM tasks WHERE chat=? AND status='active' "
        "AND (? IS NULL OR id=?) ORDER BY id",
        (chat, task_id, task_id),
    ).fetchall()
    if len(tasks) != 1:
        raise ValueError(f"Active tasks in the selected scope: {len(tasks)}. Select one task ID.")
    task = tasks[0]
    rules = json.loads(task["rules_json"])
    venue = rules.get("venue") or "关注场地"
    keys = (task["id"], task["version"])
    current = db.execute(
        "SELECT captured_at, source, inventory_status, result_json FROM observations "
        "WHERE task_id=? AND version=? ORDER BY "
        "julianday(COALESCE(requested_at, received_at)) DESC, id DESC LIMIT 1",
        keys,
    ).fetchone()
    if current is None:
        return [venue, "等待首次采集", "-", "-", "采集时间未记录", "未知"]

    status = current["inventory_status"]
    live = status in ("partial", "complete") and current["source"] == "live"
    captured = observed_time(current["captured_at"]) if live else None
    if captured is None:
        previous = db.execute(
            "SELECT captured_at FROM observations WHERE task_id=? AND version=? "
            "AND source='live' AND inventory_status IN ('complete','partial') "
            "ORDER BY julianday(captured_at) DESC, id DESC LIMIT 1",
            keys,
        ).fetchone()
        last = observed_time(previous[0]) if previous else None
        shown = f"上次采集 {last:%m-%d %H:%M}" if last else "采集时间未记录"
        return [venue, "本轮未取得余场", "-", "-", shown, "未知"]

    shown = f"采集 {captured:%m-%d %H:%M}"
    if now - captured > timedelta(minutes=35) or captured > now + timedelta(seconds=5):
        return [venue, "余场数据已过期", "-", "-", shown, "等待新一轮采集"]

    result = json.loads(current["result_json"] or "{}")
    coverage = "部分覆盖" if status == "partial" or result.get("issues") else "完整覆盖"
    windows = []
    for entry in result.get("windows", {}).values():
        if entry.get("status") != "available" or not entry.get("choices"):
            continue
        start = datetime.fromisoformat(entry["date"]).replace(tzinfo=SHANGHAI)
        start += timedelta(minutes=entry["start"])
        if start >= now + timedelta(minutes=rules.get("lead_min", 0)):
            windows.append(entry)

    if not windows:
        label = "本轮暂无匹配" if coverage == "完整覆盖" else "已读范围暂无匹配"
        return [venue, label, "-", "-", shown, coverage]

    picked = min(windows, key=lambda item: (item["date"], item["start"], item["end"]))
    choice = min(picked["choices"], key=lambda item: item["total_fen"])
    start_h, start_m = divmod(picked["start"], 60)
    end_h, end_m = divmod(picked["end"], 60)
    window = f'{picked["date"][5:]} {start_h:02}:{start_m:02}-{end_h:02}:{end_m:02}'
    total = f'合计 {choice["total_fen"] / 100:g} 元'
    return [picked["venue"], window, total, choice["court"], shown, coverage]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path.home() / ".local/state/tennis/standalone.sqlite")
    parser.add_argument("--task-id", type=int)
    parser.add_argument("--chat", default=OPERATOR)
    args = parser.parse_args()
    try:
        uri = args.db.expanduser().resolve(strict=True).as_uri() + "?mode=ro"
        with sqlite3.connect(uri, uri=True, timeout=2) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN")
            lines = latest_frame(db, args.chat, args.task_id, datetime.now(SHANGHAI))
        lines = [" ".join(str(line).split())[:80] or "-" for line in lines]
        payload = "\n".join(lines).encode("utf-8")
        if len(payload) > 900:
            raise ValueError("Display snapshot exceeds frame capacity")
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError) as error:
        print(f"Could not read the Tennis display snapshot: {error}", file=sys.stderr)
        return 1
    sys.stdout.buffer.write(f"TENNIS_DATA {len(payload)}\n".encode() + payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
