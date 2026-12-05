#!/usr/bin/env python3
"""Read the configured Green Tennis source once and publish a display snapshot."""

import argparse
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from zoneinfo import ZoneInfo


SHANGHAI = ZoneInfo("Asia/Shanghai")
VENUE_ID = "green-tennis-center"
LOCAL_ENVIRONMENT_KEYS = (
    "PATH", "DISPLAY", "XAUTHORITY", "LD_LIBRARY_PATH",
    "MAGICK_CODER_MODULE_PATH", "MAGICK_CONFIGURE_PATH", "LANG", "XDG_STATE_HOME",
)


def monitor_environment(pid):
    raw = Path(f"/proc/{pid}/environ").read_bytes()
    return dict(
        item.split("=", 1) for item in raw.decode(errors="replace").split("\0") if "=" in item
    )


def capture(project, monitor, day, start, end, timeout, *, day_end=None):
    config = json.loads(Path(monitor["TENNIS_SOURCE_CONFIG"]).read_text())
    source = next(item for item in config["sources"] if item["venue_id"] == VENUE_ID)
    executable = project / ".venv/bin/python"
    command = [str(executable) if arg == "{python}" else os.path.expanduser(arg)
               for arg in source["command"]]
    if command[1:3] != ["-m", "tennis.wechat_session"]:
        raise ValueError("Unexpected Green Tennis collector command")

    env = dict(os.environ)
    env.update({key: monitor[key] for key in LOCAL_ENVIRONMENT_KEYS if key in monitor})
    env.update({
        "OMP_THREAD_LIMIT": "1",
        "OMP_NUM_THREADS": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "TENNIS_COLLECTOR_DEADLINE_MONOTONIC": str(time.monotonic() + timeout),
    })
    now = datetime.now(SHANGHAI)
    request = {
        "rules": {"venue": "绿茵网球中心", "date_start": day, "date_end": day_end or day,
                  "start_min": start, "end_min": end},
        "now": now.isoformat(),
        "requested_at": now.isoformat(),
    }
    # Keep the OCR models and private screenshots in tmpfs. Using on-disk
    # scratch makes this 2 GB VPS contend with WeChat's swap I/O.
    with tempfile.TemporaryDirectory(dir="/dev/shm", prefix="tennis-display-") as scratch:
        source_models = Path(monitor["TESSDATA_PREFIX"])
        models = Path(scratch) / "models"
        models.mkdir()
        for language in ("chi_sim", "eng"):
            name = f"{language}.traineddata"
            shutil.copyfile(source_models / name, models / name)
        for directory in ("configs", "tessconfigs"):
            if (source_models / directory).is_dir():
                shutil.copytree(source_models / directory, models / directory)
        if not (models / "configs" / "tsv").is_file():
            raise ValueError("Tesseract TSV configuration is missing")
        env.update({"TESSDATA_PREFIX": str(models), "TMPDIR": scratch})

        worker = subprocess.Popen(
            command, cwd=project, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, start_new_session=True,
        )
        try:
            out, err = worker.communicate(json.dumps(request, ensure_ascii=False), timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(worker.pid, signal.SIGTERM)
            try:
                worker.communicate(timeout=12)
            except subprocess.TimeoutExpired:
                os.killpg(worker.pid, signal.SIGKILL)
                worker.communicate()
            raise TimeoutError("Green Tennis collector timed out") from None

    if worker.returncode:
        reason = next((line for line in err.splitlines()
                       if line.startswith(("WeChat session:", "TENNIS_SOURCE_STATUS="))),
                      "Green Tennis collector failed")
        raise ValueError(reason[:180])
    snapshot = json.loads(out)
    if snapshot.get("source") != "live":
        raise ValueError("Collector did not return live data")
    return snapshot


def display_snapshot(snapshot, day, start, end, now):
    venue = next(item for item in snapshot["venues"] if item["id"] == VENUE_ID)
    observation = venue["days"][day]
    coverage = observation["coverage"]
    if coverage not in ("complete", "partial"):
        raise ValueError(observation.get("reason") or "No verified observation for Green Tennis")
    captured_at = datetime.fromisoformat(observation["captured_at"])
    if captured_at.tzinfo is None or not timedelta(0) <= now - captured_at <= timedelta(minutes=10):
        raise ValueError("Collector returned a stale or invalid observation time")
    if coverage == "partial" and not any(left <= start and end <= right
                                         for left, right in observation.get("covered_minutes", [])):
        raise ValueError("Requested hour was outside the verified coverage")
    slots = [slot for slot in observation["slots"]
             if slot.get("status") == "available" and slot.get("start") == start
             and slot.get("end") == end and type(slot.get("price_fen")) is int]

    start_h, start_m = divmod(start, 60)
    end_h, end_m = divmod(end, 60)
    period = f"{day[5:]} {start_h:02}:{start_m:02}-{end_h:02}:{end_m:02}"
    if slots:
        prices = [slot["price_fen"] for slot in slots]
        availability = f"{len(slots)}片可订 {min(prices) / 100:g}元起"
        detail = "源页 标准场待核实"
    else:
        availability = "已读范围暂无可订"
        detail = "源页观察"
    return {
        "captured_at": captured_at.isoformat(),
        "lines": [
            "绿茵网球中心", period, availability, detail,
            "采集 " + captured_at.astimezone(SHANGHAI).strftime("%m-%d %H:%M:%S"),
            "完整覆盖" if coverage == "complete" else "部分覆盖",
        ],
    }


def publish(path, snapshot):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, prefix=".snapshot-", delete=False,
    ) as temp:
        staged = Path(temp.name)
        json.dump(snapshot, temp, ensure_ascii=False)
    try:
        os.replace(staged, path)
    finally:
        staged.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--monitor-pid", type=int)
    parser.add_argument("--timeout", type=int, default=155)
    args = parser.parse_args()
    now = datetime.now(SHANGHAI)
    day = (now.date() + timedelta(days=1)).isoformat()
    try:
        monitor_pid = args.monitor_pid
        if monitor_pid is None:
            monitor_pid = int(subprocess.check_output([
                "systemctl", "--user", "show", "tennis-monitor.service", "-p", "MainPID", "--value",
            ], text=True, timeout=5))
        if monitor_pid < 2:
            raise ValueError("Tennis monitor service is inactive")
        monitor = monitor_environment(monitor_pid)
        data = capture(args.project, monitor, day, 360, 420, args.timeout)
        snapshot = display_snapshot(data, day, 360, 420, datetime.now(SHANGHAI))
        publish(args.snapshot, snapshot)
    except (OSError, ValueError, KeyError, StopIteration, TypeError, subprocess.SubprocessError) as error:
        print(f"Green snapshot unavailable: {error}", file=sys.stderr)
        return 1
    print(json.dumps(snapshot, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
