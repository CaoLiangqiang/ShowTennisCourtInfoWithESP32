"""Verified hourly grid evidence and cache publication for Biyun."""

from datetime import datetime, timedelta
import json
import os
import re
from pathlib import Path
import tempfile
from zoneinfo import ZoneInfo


STATE = Path.home() / ".local/state/tennis-direct"
TARGET_NAME = "碧云网球中心"
TARGET_ID = "biyun-tennis-center"
SHANGHAI = ZoneInfo("Asia/Shanghai")


def visible_court_headings(words, rect):
    """Use only complete, individually positioned court labels from the exact grid."""
    from tennis.wechat_screen import _words_in
    words = sorted(_words_in(words, tuple(rect)), key=lambda word: word.left)
    label_pattern = re.compile(r"(?:室内|室外)0?\d{1,2}(?:号(?:网球)?场(?:地)?|号|场)?|"
                               r"(?:网球)?0?\d{1,2}号(?:网球)?场(?:地)?")
    matches = set()
    for index, first in enumerate(words):
        combined, right = "", first.left
        for word in words[index:]:
            if word.left - right > 16 or abs(word.y - first.y) > 7:
                break
            combined += word.text.replace(" ", "")
            right = word.left + word.width
            if label_pattern.fullmatch(combined):
                matches.add((first.left, right, combined))
    maximal = [match for match in matches if not any(
        other[0] <= match[0] and match[1] <= other[1] and
        (other[0], other[1]) != (match[0], match[1]) for other in matches)]
    ordered = sorted(maximal)
    labels = [label for _, _, label in ordered]
    columns = [(left + right) / 2 for left, right, _ in ordered]
    if not labels or len(set(labels)) != len(labels) or any(b - a < 38 for a, b in zip(columns, columns[1:])):
        raise RuntimeError("No independently identifiable court headers in the date grid")
    return labels, columns


def read_price_cells(path, image, words, args, configured, *, columns=None, require_target=True, anchors=None):
    from decimal import Decimal
    from tennis.wechat_screen import _PRICE, _clock, _is_white_cell, _normal_text, _words_in
    if columns is None:
        raise ValueError("verified court column anchors are required")
    spacing=min((b-a for a,b in zip(columns,columns[1:])), default=80)
    grid=_words_in(words,tuple(args.grid))
    times_by_row=sorted(((t,w) for w in grid if w.x<args.clocks_end and (t:=_clock(w)) is not None),
                         key=lambda item:item[1].y)
    duplicate_times = {minute for minute, _ in times_by_row
                       if sum(value == minute for value, _ in times_by_row) > 1}
    slots=[]
    for (start,top),(end,bottom) in zip(times_by_row,times_by_row[1:]):
        if start in duplicate_times or end in duplicate_times or end-start!=60 or bottom.y-top.y<10:
            continue
        if anchors is not None:
            anchors[start] = top.y
            anchors[end] = bottom.y
        for court,x in zip(configured,columns):
            cell=[w for w in grid if abs(w.x-x)<spacing*.40 and top.y<w.y<bottom.y]
            text=_normal_text(cell)
            prices=[m for w in cell if (m:=_PRICE.fullmatch(w.text.replace(" ",""))) is not None]
            status, price = "unknown", None
            if len(prices)==1 and _is_white_cell(image,x=x,row_top=top.y,row_bottom=bottom.y,spacing=spacing):
                status, price = "available", int(Decimal(prices[0].group(1))*100)
            elif not prices and ("售罄" in text or "已出售" in text):
                status = "sold"
            slots.append(dict(court=court,stable=True,start=start,end=end,status=status,price_fen=price))
    if not slots or (require_target and not any(s["start"]==args.start and s["end"]==args.start+60
                            and s["status"]=="available" for s in slots)):
        raise RuntimeError("No fully bounded verified available slot for the same selected hour")
    return slots


def merge_frame(evidence, previous, rows, anchors):
    """Extend partial evidence after two unchanged clock anchors move together."""
    current = {(row["court"], row["start"], row["end"]): row for row in rows
               if row["status"] in ("available", "sold")}
    if previous is not None:
        shared = previous.keys() & anchors.keys()
        shifts = [previous[hour] - anchors[hour] for hour in shared]
        if len(shifts) < 2 or min(shifts) < 12 or max(shifts) - min(shifts) > 4:
            return None
        conflicts = {key for key in evidence.keys() & current.keys() if evidence[key] != current[key]}
        if conflicts:
            for key in conflicts:
                del evidence[key]
            return None
    evidence.update(current)
    return anchors


def publish(day, slots, cap):
    target = STATE / "nearby-third-grids.json"
    now_day = datetime.now(SHANGHAI).date()
    last_day = (now_day + timedelta(days=13 - now_day.weekday())).isoformat()
    if not now_day.isoformat() <= day <= last_day:
        return False
    old = {}
    if target.is_file():
        raw = json.loads(target.read_text(encoding="utf-8"))
        venues = raw.get("venues", [])
        if raw.get("source") != "live" or len(venues) != 1 or venues[0].get("id") != TARGET_ID:
            raise RuntimeError("Existing nearby cache does not identify the enrolled live venue")
        old = venues[0]["days"]
    prior = old.get(day)
    if prior:
        prior_capture = datetime.fromisoformat(prior["captured_at"])
        if prior_capture.tzinfo is not None and prior_capture >= cap:
            return False
    current = {key: value for key, value in old.items() if now_day.isoformat() <= key <= last_day}
    current[day] = {"coverage": "partial", "captured_at": cap.isoformat(),
                    "slots": sorted(slots, key=lambda slot: (slot["start"], slot["court"]))}
    result = {"source": "live", "venues": [{"id": TARGET_ID, "name": TARGET_NAME, "days": current}]}
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=STATE,
                                     prefix=".nearby-third-", delete=False) as output:
        staged = Path(output.name)
        json.dump(result, output, ensure_ascii=False)
    try:
        os.chmod(staged, 0o600)
        os.replace(staged, target)
    finally:
        staged.unlink(missing_ok=True)
    return True
