"""Turn one short Mandarin utterance into a Green Tennis query preview."""

from datetime import date, datetime, timedelta
from pathlib import Path
import re
import subprocess
import unicodedata

from calendar_snapshot import SHANGHAI


MIN_PCM_BYTES = 12_800
MAX_PCM_BYTES = 160_000
VOICE_PREFIX = "TENNIS_VOICE1\n"
ASR_TIMEOUT = 7

NUM = r"(?:[0-9]{1,2}|[零〇一二两三四五六七八九十]{1,3})"
PERIOD = r"(?:凌晨|清晨|早上|上午|中午|下午|傍晚|晚上)"
CLOCK = rf"{NUM}(?:(?:点|时)(?:整|钟)?|:00)?"
RANGE = re.compile(
    rf"(?<![0-9零〇一二两三四五六七八九十:])"
    rf"(?P<start_period>{PERIOD})?(?P<start>{CLOCK})"
    rf"(?:到|至|[-~—–])(?P<end_period>{PERIOD})?(?P<end>{CLOCK})"
    rf"(?![0-9零〇一二两三四五六七八九十:半分])"
)
DAY = re.compile(
    rf"(?P<iso>[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}})"
    rf"|(?P<month>{NUM})月(?P<day>{NUM})(?:日|号)"
    rf"|(?P<relative>大后天|后天|明天|今天|今晚|今早|明晚|明早)"
    rf"|(?P<week>本|这|下)?(?:周|星期|礼拜)(?P<weekday>[一二三四五六日天1-7])"
)
GREEN = re.compile(r"[绿綠][茵荫阴音](?:网球(?:运动)?中心|网球场|网球馆|球场)?|律因网球中心")
FILLER = re.compile(
    r"(?:请|麻烦|帮我|我想|查询|查找|查|差|看|找|一下|的|在|有没有|是否有|有空|"
    r"还有|有场|空位|空场|场地|余场|球场|能预订|可以预订|能订|可订|预订|打球|吗|么|呢|谢谢)*"
)
RELATIVE = {
    "今天": (0, None), "明天": (1, None), "后天": (2, None), "大后天": (3, None),
    "今晚": (0, "晚上"), "今早": (0, "早上"), "明晚": (1, "晚上"), "明早": (1, "早上"),
}
DIGITS = dict(zip("〇一二三四五六七八九", range(10)), 零=0, 两=2)


def error_wire(reason):
    return f"{VOICE_PREFIX}ERROR,{reason}\n".encode("ascii")


def _number(text):
    if text.isascii() and text.isdigit():
        return int(text)
    if text.count("十") == 1:
        left, right = text.split("十")
        if (not left or left in DIGITS) and (not right or right in DIGITS):
            return 10 * (DIGITS[left] if left else 1) + (DIGITS[right] if right else 0)
    elif text and all(character in DIGITS for character in text):
        return int("".join(str(DIGITS[character]) for character in text))
    return None


def _requested_day(match, today):
    if match["relative"]:
        delta, period = RELATIVE[match["relative"]]
        return today + timedelta(days=delta), period
    if match["weekday"]:
        label = match["weekday"].replace("天", "日")
        weekday = int(label) - 1 if label.isascii() else "一二三四五六日".index(label)
        offset = weekday - today.weekday()
        if match["week"] == "下" or (match["week"] is None and offset < 0):
            offset += 7
        return today + timedelta(days=offset), None
    if match["iso"]:
        return date.fromisoformat(match["iso"]), None
    month, day = _number(match["month"]), _number(match["day"])
    if month is None or day is None:
        raise ValueError("Invalid spoken date")
    year = today.year + (month < today.month)
    return date(year, month, day), None


def _hour(clock, period):
    digits = re.split(r"[:点时]", clock, maxsplit=1)[0]
    value = _number(digits)
    if value is None:
        return None
    if re.fullmatch(r"[0-9]{2}:00", clock) and period is None:
        return value
    if period in {"清晨", "早上", "上午", "凌晨"}:
        return value if 0 <= value < 12 else None
    if period == "中午":
        return 13 if value == 1 else value if 11 <= value <= 13 else None
    if period in {"下午", "傍晚", "晚上"}:
        if period == "下午":
            return value + 12 if 1 <= value < 12 else value if 13 <= value <= 23 else None
        if value == 12 and period == "晚上":
            return 24
        return value + 12 if 5 <= value < 12 else value if 17 <= value <= 24 else None
    return value if value == 0 or 13 <= value <= 24 else None


def query_preview(transcript, *, now=None):
    """Accept one day and hour range for the configured Green venue."""
    text = unicodedata.normalize("NFKC", transcript).lower()
    text = re.sub(r"[\s，,。！？!?、；;·]+", "", text)
    if not text:
        return error_wire("NO_SPEECH")
    if len(text) > 160:
        return error_wire("UNAVAILABLE")

    venues = list(GREEN.finditer(text))
    days = list(DAY.finditer(text))
    if len(venues) > 1:
        return error_wire("VENUE")
    if len(days) != 1:
        return error_wire("DATE")
    day_match = days[0]
    # Keep the same offsets but hide date digits and separators from the clock parser.
    time_text = text[:day_match.start()] + " " * len(day_match.group()) + text[day_match.end():]
    times = list(RANGE.finditer(time_text))
    if len(times) != 1 or "半" in text:
        return error_wire("TIME")

    now = now or datetime.now(SHANGHAI)
    today = now.astimezone(SHANGHAI).date()
    try:
        selected, implied_period = _requested_day(days[0], today)
    except (TypeError, ValueError):
        return error_wire("DATE")
    if not 0 <= (selected - today).days <= 13 - today.weekday():
        return error_wire("DATE")

    time_match = times[0]
    start_period = time_match["start_period"] or implied_period
    end_period = time_match["end_period"] or start_period
    if implied_period and any(period is not None and period != implied_period
                              for period in (start_period, end_period)):
        return error_wire("TIME")
    if not any(mark in time_match.group() for mark in ("点", "时", ":")):
        return error_wire("TIME")
    start = _hour(time_match["start"], start_period)
    end = _hour(time_match["end"], end_period)
    if start is None or end is None or not 0 <= start < end <= 24:
        return error_wire("TIME")

    tail = []
    end_of_previous = 0
    for match in sorted([*venues, day_match, time_match], key=lambda field: field.start()):
        if match.start() < end_of_previous:
            return error_wire("TIME")
        tail.append(text[end_of_previous:match.start()])
        end_of_previous = match.end()
    tail.append(text[end_of_previous:])
    if not FILLER.fullmatch("".join(tail)):
        return error_wire("TIME" if venues else "VENUE")
    return f"{VOICE_PREFIX}GREEN,{selected.isoformat()},{start:02d},{end:02d}\n".encode("ascii")


class VoiceRecognizer:
    def __init__(self, python_path, model_dir):
        child = Path(__file__).with_name("voice_asr.py")
        self.command = (str(python_path), str(child), "--model", str(model_dir))

    def __call__(self, pcm):
        try:
            result = subprocess.run(self.command, input=pcm, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    timeout=ASR_TIMEOUT, check=True)
            return query_preview(result.stdout.decode("utf-8"))
        except (OSError, subprocess.SubprocessError, UnicodeDecodeError):
            return error_wire("UNAVAILABLE")
