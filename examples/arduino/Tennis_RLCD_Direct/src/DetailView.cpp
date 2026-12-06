#include "DetailView.h"

#include <stdio.h>
#include <string.h>

#include "CalendarView.h"

extern "C" {
LV_FONT_DECLARE(rlcd_chinese_20)
}

namespace tennis_detail {
namespace {

constexpr int kScreenWidth = 400;
constexpr size_t kMaxPayloadBytes = 899;
constexpr int32_t kMaxPriceFen = 1000000;
constexpr int kGridX = 14;
constexpr int kGridY = 66;
constexpr int kFirstShownHour = 10;
constexpr int kEndShownHour = 22;
constexpr int kColumns = 3;
constexpr int kCellWidth = 124;
constexpr int kCellHeight = 44;

static bool isDigit(char value) {
  return value >= '0' && value <= '9';
}

static bool readTwoDigits(const char *text, uint8_t *value) {
  if (!isDigit(text[0]) || !isDigit(text[1])) {
    return false;
  }
  *value = static_cast<uint8_t>((text[0] - '0') * 10 + text[1] - '0');
  return true;
}

static bool nextLine(const char **cursor, const char *end, const char **line, size_t *length) {
  const char *newline = static_cast<const char *>(memchr(*cursor, '\n', end - *cursor));
  if (newline == nullptr || newline == *cursor) {
    return false;
  }
  *line = *cursor;
  *length = static_cast<size_t>(newline - *cursor);
  *cursor = newline + 1;
  return true;
}

static bool readDate(const char *text, char *date) {
  memcpy(date, text, 10);
  date[10] = '\0';
  return tennis_calendar::weekdayLabel(date) != nullptr;
}

static bool validTimestamp(const char *text) {
  char date[11];
  uint8_t hour;
  uint8_t minute;
  uint8_t second;
  return readDate(text, date) && text[10] == ' ' && text[13] == ':' && text[16] == ':' &&
         readTwoDigits(text + 11, &hour) && readTwoDigits(text + 14, &minute) &&
         readTwoDigits(text + 17, &second) && hour < 24 && minute < 60 && second < 60;
}

static bool readHourValue(const char *text, size_t length, int32_t *value) {
  if (length == 1) {
    switch (text[0]) {
      case '-': *value = kUnknown; return true;
      case 'X': *value = kSold; return true;
      case 'A': *value = kAvailable; return true;
    }
  }
  if (length == 0 || length > 7 || (length > 1 && text[0] == '0')) {
    return false;
  }
  int32_t fen = 0;
  for (size_t i = 0; i < length; ++i) {
    if (!isDigit(text[i])) {
      return false;
    }
    fen = fen * 10 + text[i] - '0';
  }
  if (fen > kMaxPriceFen) {
    return false;
  }
  *value = fen;
  return true;
}

static bool readCourt(const char *line, size_t length, Court *court) {
  if (length < 5 + 2 * kDayHours || memcmp(line, "OUT0", 4) != 0 || line[4] < '1' || line[4] > '3') {
    return false;
  }
  court->court = static_cast<uint8_t>(line[4] - '0');
  const char *separator = line + 5;
  const char *end = line + length;
  for (int hour = 0; hour < kDayHours; ++hour) {
    if (separator == end || *separator != ',') {
      return false;
    }
    const char *field = separator + 1;
    const char *next = static_cast<const char *>(memchr(field, ',', end - field));
    separator = next == nullptr ? end : next;
    if (!readHourValue(field, static_cast<size_t>(separator - field), &court->hours[hour])) {
      return false;
    }
  }
  return separator == end;
}

static void formatHourValue(int32_t value, char *text, size_t capacity) {
  if (value < 0) {
    snprintf(text, capacity, "%s", value == kSold ? "X" : value == kAvailable ? "OK" : "--");
  } else if (value % 100 == 0) {
    snprintf(text, capacity, "%ld", static_cast<long>(value / 100));
  } else {
    snprintf(text, capacity, "%ld.%02ld", static_cast<long>(value / 100), static_cast<long>(value % 100));
  }
}

static void addText(lv_obj_t *page, const char *text, int x, int y, int width,
                    const lv_font_t *font, lv_text_align_t alignment, bool white, bool bold) {
  for (int copy = 0; copy < (bold ? 2 : 1); ++copy) {
    lv_obj_t *label = lv_label_create(page);
    lv_obj_set_pos(label, x + copy, y);
    lv_obj_set_width(label, width);
    lv_label_set_long_mode(label, LV_LABEL_LONG_MODE_CLIP);
    lv_obj_set_style_text_font(label, font, LV_PART_MAIN);
    lv_obj_set_style_text_align(label, alignment, LV_PART_MAIN);
    lv_obj_set_style_text_color(label, white ? lv_color_white() : lv_color_black(), LV_PART_MAIN);
    lv_label_set_text(label, text);
  }
}

static void fill(lv_obj_t *page, int x, int y, int width, int height, bool black) {
  lv_obj_t *area = lv_obj_create(page);
  lv_obj_remove_style_all(area);
  lv_obj_set_pos(area, x, y);
  lv_obj_set_size(area, width, height);
  lv_obj_set_style_bg_color(area, black ? lv_color_black() : lv_color_white(), LV_PART_MAIN);
  lv_obj_set_style_bg_opa(area, LV_OPA_COVER, LV_PART_MAIN);
  lv_obj_clear_flag(area, LV_OBJ_FLAG_SCROLLABLE);
}

static void formatHours(uint8_t start, uint8_t end, char *text, size_t capacity) {
  snprintf(text, capacity, "%02u:00-%02u:00", static_cast<unsigned>(start), static_cast<unsigned>(end));
}

static void drawDay(lv_obj_t *page, const Window &request, const Court &court) {
  constexpr int kRows = (kEndShownHour - kFirstShownHour) / kColumns;
  fill(page, kGridX, kGridY, kColumns * kCellWidth + 1, kRows * kCellHeight + 1, true);
  for (int hour = kFirstShownHour; hour < kEndShownHour; ++hour) {
    const bool selected = hour >= request.startHour && hour < request.endHour;
    const int index = hour - kFirstShownHour;
    const int x = kGridX + (index % kColumns) * kCellWidth;
    const int y = kGridY + (index / kColumns) * kCellHeight;
    const int inset = selected ? 3 : 1;
    const int priceTop = selected ? 22 : inset;
    fill(page, x + inset, y + priceTop, kCellWidth + 1 - 2 * inset, kCellHeight - priceTop + 1 - inset, false);

    char clock[16];
    char value[12];
    formatHours(hour, hour + 1, clock, sizeof(clock));
    formatHourValue(court.hours[hour], value, sizeof(value));
    addText(page, clock, x + 3, y + 3, kCellWidth - 5, &lv_font_montserrat_16,
            LV_TEXT_ALIGN_CENTER, selected, selected);
    addText(page, value, x + 3, y + 25, kCellWidth - 5,
            &lv_font_montserrat_14,
            LV_TEXT_ALIGN_CENTER, false, court.hours[hour] >= 0);
  }
  addText(page, "CNY/H    OK OPEN    X SOLD    -- UNKNOWN",
          kGridX, 247, 372, &lv_font_montserrat_12, LV_TEXT_ALIGN_LEFT, false, false);
}

}  // namespace

bool parsePayload(const uint8_t *body, size_t length, Snapshot *snapshot) {
  static constexpr char kHeader[] = "TENNIS_DAY1";
  if (body == nullptr || snapshot == nullptr || length == 0 || length > kMaxPayloadBytes ||
      body[length - 1] != '\n') {
    return false;
  }

  const char *cursor = reinterpret_cast<const char *>(body);
  const char *end = cursor + length;
  const char *line;
  size_t lineLength;
  if (!nextLine(&cursor, end, &line, &lineLength) || lineLength != sizeof(kHeader) - 1 ||
      memcmp(line, kHeader, lineLength) != 0) {
    return false;
  }

  Snapshot candidate = {};
  Window &window = candidate.window;
  if (!nextLine(&cursor, end, &line, &lineLength) || (lineLength != 18 && lineLength != 36) ||
      line[10] != ',' || line[13] != ',' || line[16] != ',' || !readDate(line, window.date) ||
      !readTwoDigits(line + 11, &window.startHour) || !readTwoDigits(line + 14, &window.endHour) ||
      window.startHour >= window.endHour || window.endHour > 24) {
    return false;
  }
  if (lineLength == 18) {
    if (line[17] != '-' || cursor != end) {
      return false;
    }
  } else {
    if (!validTimestamp(line + 17)) {
      return false;
    }
    memcpy(candidate.capturedAt, line + 17, 19);
  }

  uint8_t seenCourts = 0;
  while (cursor != end) {
    if (candidate.count >= kMaxCourts || !nextLine(&cursor, end, &line, &lineLength) ||
        !readCourt(line, lineLength, &candidate.courts[candidate.count])) {
      return false;
    }
    const uint8_t courtBit = uint8_t{1} << (candidate.courts[candidate.count].court - 1);
    if ((seenCourts & courtBit) != 0) {
      return false;
    }
    seenCourts |= courtBit;
    ++candidate.count;
  }
  *snapshot = candidate;
  return true;
}

void draw(lv_obj_t *page, const Window &request, const Snapshot &snapshot, State state,
          int index, bool settingsSelected) {
  lv_obj_remove_style_all(page);
  lv_obj_set_style_bg_color(page, lv_color_white(), LV_PART_MAIN);
  lv_obj_set_style_bg_opa(page, LV_OPA_COVER, LV_PART_MAIN);
  lv_obj_clear_flag(page, LV_OBJ_FLAG_SCROLLABLE);

  fill(page, 0, 0, kScreenWidth, 34, true);
  addText(page, "绿茵网球中心", 14, 5, 200, &rlcd_chinese_20, LV_TEXT_ALIGN_LEFT, true, true);
  const bool hasCourts = state == State::Ready && snapshot.count != 0;
  const int shownIndex = index >= 0 && index < snapshot.count ? index : 0;
  if (hasCourts && !settingsSelected) {
    char court[24];
    snprintf(court, sizeof(court), "OUT %02u", static_cast<unsigned>(snapshot.courts[shownIndex].court));
    addText(page, court, 252, 8, 134, &lv_font_montserrat_16, LV_TEXT_ALIGN_RIGHT, true, true);
  }

  addText(page, request.date, 14, 44, 106, &lv_font_montserrat_14, LV_TEXT_ALIGN_LEFT, false, true);
  const bool selectionVisible = request.startHour < kEndShownHour && request.endHour > kFirstShownHour;
  if (selectionVisible) {
    fill(page, 123, 40, 102, 20, true);
  }
  char hours[16];
  formatHours(request.startHour, request.endHour, hours, sizeof(hours));
  addText(page, hours, 125, 43, 98, &lv_font_montserrat_12, LV_TEXT_ALIGN_CENTER, selectionVisible, true);
  char captureLabel[24] = "CAP -";
  if (state == State::Ready && snapshot.capturedAt[0] != '\0') {
    snprintf(captureLabel, sizeof(captureLabel), "CAP %s", snapshot.capturedAt + 5);
  }
  addText(page, captureLabel, 231, 44, 155, &lv_font_montserrat_12, LV_TEXT_ALIGN_RIGHT, false, false);

  if (hasCourts && !settingsSelected) {
    drawDay(page, request, snapshot.courts[shownIndex]);
  } else {
    const char *message = "NO DATA";
    if (settingsSelected) {
      message = "SET TIME";
    } else if (state == State::Loading) {
      message = "LOADING";
    } else if (state == State::Error) {
      message = "RETRY LATER";
    } else {
      message = snapshot.capturedAt[0] == '\0' ? "NO DATA" : "NO VERIFIED COURT";
    }
    fill(page, 14, 66, 372, 178, true);
    addText(page, message, 23, 141, 354, &rlcd_chinese_20, LV_TEXT_ALIGN_CENTER, true, true);
  }

  fill(page, 0, 264, kScreenWidth, 2, true);
  addText(page, settingsSelected ? "TAP FIRST" : hasCourts && shownIndex + 1 < snapshot.count ? "TAP COURT" : "TAP NEAR",
          16, 274, 156, &lv_font_montserrat_12, LV_TEXT_ALIGN_LEFT, false, true);
  addText(page, settingsSelected ? "HOLD SET" : "HOLD BACK",
          228, 274, 156, &lv_font_montserrat_12, LV_TEXT_ALIGN_RIGHT, false, true);
}

}  // namespace tennis_detail
