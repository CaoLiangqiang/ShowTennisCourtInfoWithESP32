"""Turn a short Mandarin utterance into a Tennis query preview."""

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
ASR_MIN_AVAILABLE_KIB = 256 * 1024
MEMINFO_PATH = Path("/proc/meminfo")

NUM = r"(?:[0-9]{1,2}|[零〇一二两三四五六七八九十]{1,3})"
PERIOD = r"(?:凌晨|清晨|早晨|早上|上午|中午|下午|傍晚|晚上|晚间|夜里|夜间|早|晚)"
CLOCK = rf"{NUM}(?:(?:点|时)(?:整|钟)?|:00)?"
RANGE = re.compile(
    rf"(?<![0-9零〇一二两三四五六七八九十:])"
    rf"(?P<start_period>{PERIOD})?(?P<start>{CLOCK})"
    rf"[,、]?(?:到|至|[-~—–])[,、]?(?P<end_period>{PERIOD})?(?P<end>{CLOCK})"
    rf"(?![0-9零〇一二两三四五六七八九十:半分])"
)
DAY = re.compile(
    rf"(?P<iso>[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}})"
    rf"|(?P<month>{NUM})月(?P<day>{NUM})(?:日|号)"
    rf"|(?P<relative>大后天|后天|明天|今天|[今明][早晚](?:上(?!午))?)"
    rf"|(?P<week>本|这(?:个)?|下(?:个)?)?(?:周|星期|礼拜)(?P<weekday>[一二三四五六日天1-7])"
)
DAY_PERIOD = re.compile(rf"[,、]*(?P<period>{PERIOD})")
CLOCK_NUMBER = re.compile(NUM)
PUNCTUATION = r"[,。!?、;·]"
SCOPE = re.compile(
    r"(?P<GREEN>[绿綠][茵荫阴音](?:网球(?:运动)?中心|网球场|网球馆|球场)?|律因网球中心)"
    r"|(?P<NEAR>附近(?:的?(?:网球场馆|网球场|网球馆|场馆|球场))?)"
)
FILLER = re.compile(
    r"(?:请|麻烦|帮我|我想|查询|查找|查|差|看|找|一下|的|在|有没有|是否有|有空|"
    r"还有|有场|空位|空场|场地|余场|球场|能预订|可以预订|能订|可订|预订|打球|吗|么|呢|谢谢)*"
)
RELATIVE = {
    "今天": (0, None), "明天": (1, None), "后天": (2, None), "大后天": (3, None),
    "今晚": (0, "晚上"), "今早": (0, "早上"), "明晚": (1, "晚上"), "明早": (1, "早上"),
    "今晚上": (0, "晚上"), "今早上": (0, "早上"), "明晚上": (1, "晚上"), "明早上": (1, "早上"),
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
        week = match["week"]
        if week is None and offset == 0:
            raise ValueError("A bare weekday matching today needs an explicit week")
        if (week or "").startswith("下") or (week is None and offset < 0):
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
    absolute = bool(re.fullmatch(r"[0-9]{2}:00", clock))
    if period is None:
        return value if absolute or value == 0 or 13 <= value <= 24 else None
    if period in {"清晨", "早晨", "早上", "上午", "凌晨", "早"}:
        return value if 0 <= value < 12 else None
    if period == "中午":
        return 13 if value == 1 and not absolute else value if 11 <= value <= 13 else None
    if period == "下午":
        return value + 12 if 1 <= value < 12 and not absolute else value if 13 <= value <= 23 else None
    if value == 12 and not absolute and period != "傍晚":
        return 24
    return value + 12 if 5 <= value < 12 and not absolute else value if 17 <= value <= 24 else None


def query_preview(transcript, *, now=None):
    """Accept one scope, date and hour range. An omitted scope defaults to Green."""
    text = unicodedata.normalize("NFKC", transcript).lower()
    # A break between digits must not silently turn a fragmented clock into a new one.
    if re.search(r"(?<=[0-9零〇一二两三四五六七八九十])\s+(?=[0-9零〇一二两三四五六七八九十])", text):
        return error_wire("TIME")
    text = re.sub(r"\s+", "", text)
    if not re.sub(PUNCTUATION, "", text):
        return error_wire("NO_SPEECH")
    if len(text) > 160:
        return error_wire("UNAVAILABLE")

    scopes = list(SCOPE.finditer(text))
    days = list(DAY.finditer(text))
    if len(scopes) > 1:
        return error_wire("VENUE")
    scope = scopes[0].lastgroup if scopes else "GREEN"
    if len(days) != 1:
        return error_wire("DATE")
    day_match = days[0]

    now = now or datetime.now(SHANGHAI)
    today = now.astimezone(SHANGHAI).date()
    try:
        selected, implied_period = _requested_day(days[0], today)
    except (TypeError, ValueError):
        return error_wire("DATE")
    if not 0 <= (selected - today).days <= 13 - today.weekday():
        return error_wire("DATE")

    # A period before a scope belongs to the day. A period next to a clock
    # remains attached to that clock so an explicit AM-to-PM span still works.
    detached_period = DAY_PERIOD.match(text, day_match.end())
    if detached_period and CLOCK_NUMBER.match(text, detached_period.end()):
        detached_period = None
    end_of_day = detached_period.end() if detached_period else day_match.end()
    day_period = detached_period["period"] if detached_period else implied_period
    date_periods = {period for period in (implied_period, day_period) if period}

    # Preserve offsets and punctuation while hiding the date from the clock parser.
    time_text = text[:day_match.start()] + " " * (end_of_day - day_match.start()) + text[end_of_day:]
    times = list(RANGE.finditer(time_text))
    if len(times) != 1 or "半" in text:
        return error_wire("TIME")
    time_match = times[0]
    start_period = time_match["start_period"] or day_period
    end_period = time_match["end_period"] or start_period
    if not any(mark in time_match.group() for mark in ("点", "时", ":")):
        return error_wire("TIME")
    start = _hour(time_match["start"], start_period)
    end = _hour(time_match["end"], end_period)
    if start is None or end is None or not 0 <= start < end <= 24:
        return error_wire("TIME")
    if any((_hour(time_match["start"], period), _hour(time_match["end"], period)) != (start, end)
           for period in date_periods):
        return error_wire("TIME")

    tail = []
    end_of_previous = 0
    for match in sorted([*scopes, day_match, time_match], key=lambda field: field.start()):
        if match.start() < end_of_previous:
            return error_wire("TIME")
        tail.append(text[end_of_previous:match.start()])
        end_of_previous = end_of_day if match is day_match else match.end()
    tail.append(text[end_of_previous:])
    remainder = re.sub(PUNCTUATION, "", "".join(tail))
    if not FILLER.fullmatch(remainder):
        clock_fragment = ":" in remainder or re.search(rf"{NUM}分", remainder)
        if scope == "NEAR":
            clock_fragment = clock_fragment or re.search(rf"{NUM}[点时]", remainder)
        return error_wire("TIME" if clock_fragment or (scopes and scope == "GREEN") else "VENUE")
    return f"{VOICE_PREFIX}{scope},{selected.isoformat()},{start:02d},{end:02d}\n".encode("ascii")


def _memory_too_low_for_asr():
    try:
        meminfo = MEMINFO_PATH.read_text(encoding="ascii")
    except (OSError, UnicodeError):
        return False
    match = re.search(r"^MemAvailable:[ \t]*([0-9]+)[ \t]+kB[ \t]*$", meminfo, re.MULTILINE)
    return match is not None and int(match[1]) < ASR_MIN_AVAILABLE_KIB


class VoiceRecognizer:
    def __init__(self, python_path, model_dir):
        child = Path(__file__).with_name("voice_asr.py")
        self.command = (str(python_path), str(child), "--model", str(model_dir))

    def __call__(self, pcm):
        if _memory_too_low_for_asr():
            return error_wire("BUSY")
        try:
            result = subprocess.run(self.command, input=pcm, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    timeout=ASR_TIMEOUT, check=True)
            return query_preview(result.stdout.decode("utf-8"))
        except (OSError, subprocess.SubprocessError, UnicodeDecodeError):
            return error_wire("UNAVAILABLE")
