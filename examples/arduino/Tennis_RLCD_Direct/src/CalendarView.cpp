#include "CalendarView.h"

#include <stdio.h>
#include <string.h>

#include "CalendarIcons.h"

extern "C" {
LV_FONT_DECLARE(rlcd_chinese_20)
}

namespace tennis_calendar {
namespace {

constexpr int kScreenWidth = 400;
constexpr int kTileWidth = 54;
constexpr int kTileHeight = 72;
constexpr int kIconSize = tennis_calendar_icons::kIconSize;

static_assert(kIconSize == 24, "Calendar artwork must be 24 by 24 pixels");
static_assert(kIconSize <= 32, "Calendar icon rows must fit in uint32_t");

static uint16_t ballPixels[kIconSize * kIconSize];
static uint16_t racketPixels[kIconSize * kIconSize];
static uint16_t bedPixels[kIconSize * kIconSize];
static lv_image_dsc_t ballImage = {};
static lv_image_dsc_t racketImage = {};
static lv_image_dsc_t bedImage = {};

static bool isDigit(char value) {
  return value >= '0' && value <= '9';
}

static bool parseFixedNumber(const char *text, int count, int *value) {
  int result = 0;
  for (int index = 0; index < count; ++index) {
    if (!isDigit(text[index])) {
      return false;
    }
    result = result * 10 + text[index] - '0';
  }
  *value = result;
  return true;
}

static bool isLeapYear(int year) {
  return year % 4 == 0 && (year % 100 != 0 || year % 400 == 0);
}

static int daysInMonth(int year, int month) {
  static constexpr int kDays[] = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
  return month == 2 && isLeapYear(year) ? 29 : kDays[month - 1];
}

static int weekdayForDate(int year, int month, int day) {
  int days = 0;
  for (int currentYear = 2000; currentYear < year; ++currentYear) {
    days += isLeapYear(currentYear) ? 366 : 365;
  }
  for (int currentMonth = 1; currentMonth < month; ++currentMonth) {
    days += daysInMonth(year, currentMonth);
  }
  days += day - 1;
  return (5 + days) % 7;  // 2000-01-01 was Saturday; Monday is zero.
}

static bool parseDate(const char *text, int *year, int *month, int *day) {
  if (text[4] != '-' || text[7] != '-' || !parseFixedNumber(text, 4, year) ||
      !parseFixedNumber(text + 5, 2, month) || !parseFixedNumber(text + 8, 2, day) ||
      *year < 2000 || *year > 2099 || *month < 1 || *month > 12 || *day < 1 ||
      *day > daysInMonth(*year, *month)) {
    return false;
  }
  return true;
}

static bool validTimestamp(const char *text) {
  int year;
  int month;
  int day;
  int hour;
  int minute;
  int second;
  return parseDate(text, &year, &month, &day) && text[10] == ' ' && text[13] == ':' &&
         text[16] == ':' && parseFixedNumber(text + 11, 2, &hour) &&
         parseFixedNumber(text + 14, 2, &minute) && parseFixedNumber(text + 17, 2, &second) &&
         hour <= 23 && minute <= 59 && second <= 59;
}

static bool nextLine(const char **cursor, const char *end, const char **line, size_t *length) {
  if (*cursor == end) {
    return false;
  }
  const char *start = *cursor;
  const char *newline = static_cast<const char *>(memchr(start, '\n', end - start));
  const char *finish = newline == nullptr ? end : newline;
  if (finish == start) {
    return false;
  }
  *line = start;
  *length = static_cast<size_t>(finish - start);
  *cursor = newline == nullptr ? end : newline + 1;
  return true;
}

static bool parseOffset(const char *text, size_t length, size_t *index, int *offset) {
  if (*index >= length || !isDigit(text[*index])) {
    return false;
  }
  int value = 0;
  while (*index < length && isDigit(text[*index])) {
    value = value * 10 + text[*index] - '0';
    if (value >= kCalendarDays) {
      return false;
    }
    ++*index;
  }
  *offset = value;
  return true;
}

static void prepareIcon(const uint32_t *rows, uint16_t *pixels, lv_image_dsc_t *image, bool whiteInk) {
  for (int y = 0; y < kIconSize; ++y) {
    for (int x = 0; x < kIconSize; ++x) {
      const uint32_t bit = uint32_t{1} << (kIconSize - 1 - x);
      const bool ink = (rows[y] & bit) != 0;
      pixels[y * kIconSize + x] = ink == whiteInk ? uint16_t{0xffff} : uint16_t{0x0000};
    }
  }
  image->header.magic = LV_IMAGE_HEADER_MAGIC;
  image->header.cf = LV_COLOR_FORMAT_RGB565;
  image->header.w = kIconSize;
  image->header.h = kIconSize;
  image->header.stride = kIconSize * sizeof(uint16_t);
  image->data_size = kIconSize * kIconSize * sizeof(uint16_t);
  image->data = reinterpret_cast<const uint8_t *>(pixels);
}

static void addText(lv_obj_t *page, const char *text, int x, int y, int width, const lv_font_t *font,
                    lv_text_align_t alignment, bool whiteText, bool bold = false) {
  for (int copy = 0; copy < (bold ? 2 : 1); ++copy) {
    lv_obj_t *label = lv_label_create(page);
    lv_obj_set_pos(label, x + copy, y);
    lv_obj_set_width(label, width);
    lv_label_set_long_mode(label, LV_LABEL_LONG_MODE_CLIP);
    lv_obj_set_style_text_font(label, font, LV_PART_MAIN);
    lv_obj_set_style_text_align(label, alignment, LV_PART_MAIN);
    lv_obj_set_style_text_color(label, whiteText ? lv_color_white() : lv_color_black(), LV_PART_MAIN);
    lv_label_set_text(label, text);
  }
}

static void addSmall(lv_obj_t *page, const char *text, int x, int y, int width,
                     lv_text_align_t alignment = LV_TEXT_ALIGN_LEFT, bool whiteText = false,
                     bool bold = false) {
  addText(page, text, x, y, width, &lv_font_montserrat_12, alignment, whiteText, bold);
}

static void addLarge(lv_obj_t *page, const char *text, int x, int y, int width,
                     lv_text_align_t alignment = LV_TEXT_ALIGN_LEFT, bool whiteText = false,
                     bool bold = false) {
  addText(page, text, x, y, width, &lv_font_montserrat_16, alignment, whiteText, bold);
}

static void addVenue(lv_obj_t *page, bool whiteText) {
  addText(page, "绿茵网球中心", 76, 5, 164, &rlcd_chinese_20, LV_TEXT_ALIGN_LEFT, whiteText, true);
}

static void preparePage(lv_obj_t *page) {
  lv_obj_remove_style_all(page);
  lv_obj_set_style_bg_color(page, lv_color_white(), LV_PART_MAIN);
  lv_obj_set_style_bg_opa(page, LV_OPA_COVER, LV_PART_MAIN);
  lv_obj_clear_flag(page, LV_OBJ_FLAG_SCROLLABLE);
}

static void drawBar(lv_obj_t *page, int y, int height) {
  lv_obj_t *bar = lv_obj_create(page);
  lv_obj_remove_style_all(bar);
  lv_obj_set_pos(bar, 0, y);
  lv_obj_set_size(bar, kScreenWidth, height);
  lv_obj_set_style_bg_color(bar, lv_color_black(), LV_PART_MAIN);
  lv_obj_set_style_bg_opa(bar, LV_OPA_COVER, LV_PART_MAIN);
}

static void addIcon(lv_obj_t *page, const lv_image_dsc_t *image, int x, int y) {
  lv_obj_t *icon = lv_image_create(page);
  lv_image_set_src(icon, image);
  lv_obj_set_pos(icon, x, y);
}

static void drawFocusBorder(lv_obj_t *page, int x, int y, bool white) {
  lv_obj_t *border = lv_obj_create(page);
  lv_obj_remove_style_all(border);
  lv_obj_set_pos(border, x + 3, y + 3);
  lv_obj_set_size(border, kTileWidth - 6, kTileHeight - 6);
  lv_obj_set_style_bg_opa(border, LV_OPA_TRANSP, LV_PART_MAIN);
  lv_obj_set_style_border_color(border, white ? lv_color_white() : lv_color_black(), LV_PART_MAIN);
  lv_obj_set_style_border_width(border, 1, LV_PART_MAIN);
  lv_obj_clear_flag(border, LV_OBJ_FLAG_SCROLLABLE);
}

static void dateAtOffset(const Snapshot &snapshot, int offset, int *year, int *month, int *day) {
  *year = snapshot.anchorYear;
  *month = snapshot.anchorMonth;
  *day = snapshot.anchorDay;
  while (offset-- > 0) {
    ++*day;
    if (*day > daysInMonth(*year, *month)) {
      *day = 1;
      if (++*month > 12) {
        *month = 1;
        ++*year;
      }
    }
  }
}

static void drawTile(lv_obj_t *page, const Snapshot &snapshot, int x, int y,
                     int offset, int endOffset, int focusedOffset) {
  if (offset < 0 || offset > endOffset) {
    return;
  }
  const Entry &entry = snapshot.days[offset];
  const bool full = entry.mark == Mark::Full;
  const bool hour = entry.mark == Mark::Hour;
  const bool none = entry.mark == Mark::None;
  const bool positive = full || hour;

  lv_obj_t *tile = lv_obj_create(page);
  lv_obj_remove_style_all(tile);
  lv_obj_set_pos(tile, x, y);
  lv_obj_set_size(tile, kTileWidth, kTileHeight);
  lv_obj_set_style_bg_color(tile, positive ? lv_color_black() : lv_color_white(), LV_PART_MAIN);
  lv_obj_set_style_bg_opa(tile, LV_OPA_COVER, LV_PART_MAIN);
  lv_obj_set_style_border_color(tile, lv_color_black(), LV_PART_MAIN);
  lv_obj_set_style_border_width(tile, 2, LV_PART_MAIN);
  lv_obj_clear_flag(tile, LV_OBJ_FLAG_SCROLLABLE);
  if (offset == focusedOffset) {
    drawFocusBorder(page, x, y, positive);
  }

  int year;
  int month;
  int day;
  dateAtOffset(snapshot, offset, &year, &month, &day);
  char date[8];
  snprintf(date, sizeof(date), "%02d/%02d", month, day);
  addLarge(page, date, x + 2, y + 6, 50, LV_TEXT_ALIGN_CENTER, positive, true);
  if (full) {
    addIcon(page, &racketImage, x + 2, y + 38);
    addIcon(page, &ballImage, x + 28, y + 38);
  } else if (hour) {
    addIcon(page, &ballImage, x + 15, y + 38);
  } else if (none) {
    addIcon(page, &bedImage, x + 15, y + 38);
  }
}

static void drawHourCard(lv_obj_t *page, const char *title, uint8_t hour, int x, bool editing) {
  constexpr int kCardWidth = 176;
  lv_obj_t *card = lv_obj_create(page);
  lv_obj_remove_style_all(card);
  lv_obj_set_pos(card, x, 88);
  lv_obj_set_size(card, kCardWidth, 112);
  lv_obj_set_style_bg_color(card, editing ? lv_color_black() : lv_color_white(), LV_PART_MAIN);
  lv_obj_set_style_bg_opa(card, LV_OPA_COVER, LV_PART_MAIN);
  lv_obj_set_style_border_color(card, lv_color_black(), LV_PART_MAIN);
  lv_obj_set_style_border_width(card, 2, LV_PART_MAIN);
  lv_obj_clear_flag(card, LV_OBJ_FLAG_SCROLLABLE);
  addSmall(page, title, x, 108, kCardWidth - 1, LV_TEXT_ALIGN_CENTER, editing, true);
  char time[7];
  snprintf(time, sizeof(time), "%02u:00", static_cast<unsigned>(hour));
  addLarge(page, time, x, 148, kCardWidth - 1, LV_TEXT_ALIGN_CENTER, editing, true);
}

}  // namespace

bool parsePayload(const uint8_t *body, size_t length, Snapshot *snapshot) {
  if (body == nullptr || snapshot == nullptr || length == 0 || length > 899 ||
      body[length - 1] != '\n') {
    return false;
  }
  for (size_t index = 0; index < length; ++index) {
    if (body[index] != '\n' && (body[index] < 0x20 || body[index] > 0x7e)) {
      return false;
    }
    if (body[index] == '\n' && index + 1 < length && body[index + 1] == '\n') {
      return false;
    }
  }

  const char *cursor = reinterpret_cast<const char *>(body);
  const char *end = cursor + length;
  const char *line;
  size_t lineLength;
  if (!nextLine(&cursor, end, &line, &lineLength) || lineLength != 11 ||
      memcmp(line, "TENNIS_CAL2", 11) != 0) {
    return false;
  }
  if (!nextLine(&cursor, end, &line, &lineLength) || lineLength != 18 ||
      line[10] != ',' || line[11] < '0' || line[11] > '6' || line[12] != ',' || line[15] != ',') {
    return false;
  }

  Snapshot candidate = {};
  int year;
  int month;
  int day;
  int startHour;
  int endHour;
  if (!parseDate(line, &year, &month, &day) || weekdayForDate(year, month, day) != line[11] - '0' ||
      !parseFixedNumber(line + 13, 2, &startHour) || !parseFixedNumber(line + 16, 2, &endHour) ||
      startHour >= endHour || endHour > 24) {
    return false;
  }
  candidate.valid = true;
  candidate.anchorYear = static_cast<uint16_t>(year);
  candidate.anchorMonth = static_cast<uint8_t>(month);
  candidate.anchorDay = static_cast<uint8_t>(day);
  candidate.anchorWeekday = static_cast<uint8_t>(line[11] - '0');
  candidate.startHour = static_cast<uint8_t>(startHour);
  candidate.endHour = static_cast<uint8_t>(endHour);
  const int endOffset = kCalendarDays - 1 - candidate.anchorWeekday;
  int rows = 0;

  while (nextLine(&cursor, end, &line, &lineLength)) {
    if (++rows > kCalendarDays || lineLength < 23 || lineLength > 24 ||
        (line[0] == '0' && isDigit(line[1]))) {
      return false;
    }
    size_t index = 0;
    int offset;
    if (!parseOffset(line, lineLength, &index, &offset) || offset > endOffset || index >= lineLength ||
        line[index++] != ',' || index + 2 + 19 != lineLength ||
        line[index + 1] != ',' || !validTimestamp(line + index + 2)) {
      return false;
    }
    Mark mark;
    switch (line[index]) {
      case 'F': mark = Mark::Full; break;
      case 'H': mark = Mark::Hour; break;
      case 'N': mark = Mark::None; break;
      case 'U': mark = Mark::Blank; break;
      default: return false;
    }
    Entry &entry = candidate.days[offset];
    if (entry.capturedAt[0] != 0) {
      return false;
    }
    entry.mark = mark;
    memcpy(entry.capturedAt, line + index + 2, 19);
    entry.capturedAt[19] = 0;
  }
  *snapshot = candidate;
  return true;
}

void initializeIcons() {
  prepareIcon(tennis_calendar_icons::kBallIcon, ballPixels, &ballImage, true);
  prepareIcon(tennis_calendar_icons::kRacketIcon, racketPixels, &racketImage, true);
  prepareIcon(tennis_calendar_icons::kBedIcon, bedPixels, &bedImage, false);
}

bool dateForOffset(const Snapshot &snapshot, int offset, char *out, size_t outSize) {
  const int endOffset = kCalendarDays - 1 - snapshot.anchorWeekday;
  if (!snapshot.valid || offset < 0 || offset > endOffset || out == nullptr || outSize < 11) {
    return false;
  }
  int year;
  int month;
  int day;
  dateAtOffset(snapshot, offset, &year, &month, &day);
  snprintf(out, outSize, "%04d-%02d-%02d", year, month, day);
  return true;
}

int normalizeFocus(const Snapshot &snapshot, int requestedOffset) {
  if (!snapshot.valid) {
    return -1;
  }
  const int endOffset = kCalendarDays - 1 - snapshot.anchorWeekday;
  if (requestedOffset >= 0 && requestedOffset <= endOffset) {
    return requestedOffset;
  }
  for (int offset = 0; offset <= endOffset; ++offset) {
    if (snapshot.days[offset].capturedAt[0] != 0) {
      return offset;
    }
  }
  return 0;
}

int nextFocus(const Snapshot &snapshot, int currentOffset) {
  const int endOffset = kCalendarDays - 1 - snapshot.anchorWeekday;
  if (!snapshot.valid || currentOffset < 0 || currentOffset > endOffset) {
    return normalizeFocus(snapshot, -1);
  }
  return currentOffset == endOffset ? 0 : currentOffset + 1;
}

const char *weekdayLabel(const char *date) {
  static constexpr const char *labels[] = {"MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"};
  int year;
  int month;
  int day;
  if (date == nullptr || strlen(date) != 10 || !parseDate(date, &year, &month, &day)) {
    return nullptr;
  }
  return labels[weekdayForDate(year, month, day)];
}

int focusForDate(const Snapshot &snapshot, const char *date) {
  if (date == nullptr || strlen(date) != 10) {
    return -1;
  }
  char candidate[11];
  const int endOffset = kCalendarDays - 1 - snapshot.anchorWeekday;
  for (int offset = 0; offset <= endOffset; ++offset) {
    if (dateForOffset(snapshot, offset, candidate, sizeof(candidate)) && strcmp(candidate, date) == 0) {
      return offset;
    }
  }
  return -1;
}

void captureForOffset(const Snapshot &snapshot, int offset, char *out, size_t outSize) {
  if (out == nullptr || outSize == 0) {
    return;
  }
  if (offset < 0 || offset >= kCalendarDays) {
    snprintf(out, outSize, "-");
    return;
  }
  const char *capturedAt = snapshot.days[offset].capturedAt;
  if (capturedAt[0] == 0) {
    snprintf(out, outSize, "-");
    return;
  }
  snprintf(out, outSize, "%.2s/%.2s %.8s", capturedAt + 5, capturedAt + 8, capturedAt + 11);
}

void draw(lv_obj_t *page, const Snapshot &snapshot, int focusedOffset) {
  constexpr int kCellX = 8;
  constexpr int kCellPitchX = 55;
  constexpr int kCellY = 96;
  constexpr int kCellPitchY = 78;
  static constexpr const char *kWeekdays[] = {"MO", "TU", "WE", "TH", "FR", "SA", "SU"};
  const int endOffset = kCalendarDays - 1 - snapshot.anchorWeekday;

  preparePage(page);
  drawBar(page, 0, 34);
  addLarge(page, "CAL", 16, 8, 56, LV_TEXT_ALIGN_LEFT, true, true);
  addVenue(page, true);
  addLarge(page, "LIVE", 248, 8, 136, LV_TEXT_ALIGN_RIGHT, true, true);
  char time[14];
  snprintf(time, sizeof(time), "%02u:00-%02u:00", static_cast<unsigned>(snapshot.startHour),
           static_cast<unsigned>(snapshot.endHour));
  addLarge(page, time, 16, 43, 184, LV_TEXT_ALIGN_LEFT, false, true);
  char capturedAt[20];
  captureForOffset(snapshot, focusedOffset, capturedAt, sizeof(capturedAt));
  char captureLabel[28];
  snprintf(captureLabel, sizeof(captureLabel), "CAP %s", capturedAt);
  addSmall(page, captureLabel, 220, 46, 164, LV_TEXT_ALIGN_RIGHT, false, true);
  drawBar(page, 61, 2);
  for (int column = 0; column < 7; ++column) {
    addSmall(page, kWeekdays[column], kCellX + column * kCellPitchX, 70, 54,
             LV_TEXT_ALIGN_CENTER, false, true);
  }
  drawBar(page, 89, 2);
  for (int row = 0; row < 2; ++row) {
    for (int column = 0; column < 7; ++column) {
      const int offset = row * 7 + column - snapshot.anchorWeekday;
      drawTile(page, snapshot, kCellX + column * kCellPitchX, kCellY + row * kCellPitchY,
               offset, endOffset, focusedOffset);
    }
  }
  drawBar(page, 264, 2);
  addSmall(page, "TAP DAY", 16, 274, 156, LV_TEXT_ALIGN_LEFT, false, true);
#if __has_include("../VoiceRecorder.h")
  addSmall(page, "BOOT MIC", 149, 274, 102, LV_TEXT_ALIGN_CENTER, false, true);
#endif
  addSmall(page, "HOLD DETAIL", 228, 274, 156, LV_TEXT_ALIGN_RIGHT, false, true);
}

void drawSettings(lv_obj_t *page, uint8_t startHour, uint8_t endHour, bool editingEnd, bool saveError) {
  preparePage(page);
  drawBar(page, 0, 34);
  addLarge(page, "SET", 16, 8, 56, LV_TEXT_ALIGN_LEFT, true, true);
  addVenue(page, true);
  drawHourCard(page, "START", startHour, 16, !editingEnd);
  drawHourCard(page, "END", endHour, 208, editingEnd);
  if (saveError) {
    addLarge(page, "SAVE FAILED", 16, 222, 368, LV_TEXT_ALIGN_CENTER, false, true);
  }
  drawBar(page, 264, 2);
  addSmall(page, "TAP +1H", 16, 274, 156, LV_TEXT_ALIGN_LEFT, false, true);
  addSmall(page, editingEnd ? "HOLD SAVE" : "HOLD END", 228, 274, 156, LV_TEXT_ALIGN_RIGHT, false, true);
}

}  // namespace tennis_calendar
