"""Verified hourly grid evidence and cache publication for Yuzhou."""

from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import tempfile
from zoneinfo import ZoneInfo


STATE = Path.home() / ".local/state/tennis-direct"
TARGET_NAME = "禹洲国际网球场"
TARGET_ID = "yuzhou-international"
SHANGHAI = ZoneInfo("Asia/Shanghai")


def prove_court_columns(words, rect, labels, image):
    from tennis.wechat_screen import _words_in, _normal_text
    words=sorted(_words_in(words,tuple(rect)),key=lambda w:w.left)
    matches=[]
    for label in labels:
        coords=[]
        for i,first in enumerate(words):
            right=first.left
            group=[]
            for w in words[i:]:
                if w.left-right>18 or abs(w.y-first.y)>8:
                    break
                group.append(w)
                text=_normal_text(group)
                right=w.left+w.width
                if text==label:
                    coords.append((first.left,right))
                    break
                if not label.startswith(text): break
        if len(coords)!=1:
            raise RuntimeError(f'Each configured court heading must appear once: {label}')
        matches.append((coords[0][0]+coords[0][1])/2)
    if not matches or any(b-a<35 for a,b in zip(matches,matches[1:])):
        raise RuntimeError('Court headings must be individually verified and ordered left-to-right')
    return matches


def read_price_cells(path, image, words, args, configured, *, columns=None, require_target=True, anchors=None):
    from decimal import Decimal
    from tennis.wechat_screen import _PRICE, _clock, _is_white_cell, _normal_text, _words_in
    if columns is None:
        columns=prove_court_columns(words,args.header,configured,image)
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
    target = STATE / "nearby-second-grids.json"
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
                                     prefix=".nearby-second-", delete=False) as output:
        staged = Path(output.name)
        json.dump(result, output, ensure_ascii=False)
    try:
        os.chmod(staged, 0o600)
        os.replace(staged, target)
    finally:
        staged.unlink(missing_ok=True)
    return True
