#include "NearbyView.h"

#include <stdio.h>
#include <string.h>

#include "CalendarView.h"

extern "C" {
LV_FONT_DECLARE(rlcd_chinese_20)
}

namespace tennis_nearby {
namespace {

constexpr size_t kMaxPayloadBytes = 899;
constexpr int kScreenWidth = 400;
constexpr int kCardX = 14;
constexpr int kCardWidth = 372;
constexpr int kFirstCardY = 64;
constexpr int kCardHeight = 64;
constexpr int kCardGap = 4;
constexpr int kFooterY = 270;
static_assert(kFirstCardY + kVenueCount * kCardHeight + (kVenueCount - 1) * kCardGap <= kFooterY,
              "All nearby cards must fit above the footer");

struct Field {
  const char *text;
  size_t length;
};

static bool nextField(const char **cursor, const char *end, char delimiter, Field *field) {
  const char *separator = static_cast<const char *>(memchr(*cursor, delimiter, end - *cursor));
  if (separator == nullptr || separator == *cursor) {
    return false;
  }
  field->text = *cursor;
  field->length = static_cast<size_t>(separator - *cursor);
  *cursor = separator + 1;
  return true;
}

static bool equals(const Field &field, const char *literal) {
  return field.length == strlen(literal) && memcmp(field.text, literal, field.length) == 0;
}

static bool readNumber(const Field &field, uint32_t limit, uint32_t *value) {
  if (field.length == 0 || (field.length > 1 && field.text[0] == '0')) {
    return false;
  }
  uint32_t number = 0;
  for (size_t i = 0; i < field.length; ++i) {
    const char digit = field.text[i];
    if (digit < '0' || digit > '9') {
      return false;
    }
    const unsigned part = digit - '0';
    if (number > limit / 10 || (number == limit / 10 && part > limit % 10)) {
      return false;
    }
    number = number * 10 + part;
  }
  *value = number;
  return true;
}

static bool readTwoDigits(const char *text, uint8_t *value) {
  if (text[0] < '0' || text[0] > '9' || text[1] < '0' || text[1] > '9') {
    return false;
  }
  *value = static_cast<uint8_t>((text[0] - '0') * 10 + text[1] - '0');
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

static bool validName(const Field &name) {
  if (name.length == 0 || name.length > 48) {
    return false;
  }
  const uint8_t *cursor = reinterpret_cast<const uint8_t *>(name.text);
  const uint8_t *end = cursor + name.length;
  bool visible = false;
  while (cursor != end) {
    uint32_t code = *cursor++;
    uint32_t minimum = 0;
    size_t continuation = 0;
    if (code >= 0xc2 && code <= 0xdf) {
      code &= 0x1f;
      minimum = 0x80;
      continuation = 1;
    } else if (code >= 0xe0 && code <= 0xef) {
      code &= 0x0f;
      minimum = 0x800;
      continuation = 2;
    } else if (code >= 0xf0 && code <= 0xf4) {
      code &= 0x07;
      minimum = 0x10000;
      continuation = 3;
    } else if (code >= 0x80) {
      return false;
    }
    if (static_cast<size_t>(end - cursor) < continuation) {
      return false;
    }
    for (size_t i = 0; i < continuation; ++i) {
      const uint8_t byte = *cursor++;
      if ((byte & 0xc0) != 0x80) {
        return false;
      }
      code = (code << 6) | (byte & 0x3f);
    }
    if (code < minimum || code > 0x10ffff || code < 0x20 || (code >= 0x7f && code <= 0x9f) ||
        (code >= 0xd800 && code <= 0xdfff) || (code >= 0x200b && code <= 0x200f) ||
        (code >= 0x2028 && code <= 0x202e) || (code >= 0x2060 && code <= 0x206f) ||
        code == 0x00ad || code == 0x061c || code == 0xfeff) {
      return false;
    }
    visible = visible || (code != ' ' && code != 0x00a0 && code != 0x3000);
  }
  return visible;
}

static bool readVenue(const Field &row, const char *expectedCode, Venue *venue) {
  const char *cursor = row.text;
  const char *end = cursor + row.length;
  Field code, name, distance, state, count, price;
  uint32_t meters;
  uint32_t openCourts;
  if (!nextField(&cursor, end, ',', &code) || !equals(code, expectedCode) ||
      !nextField(&cursor, end, ',', &name) || !validName(name) ||
      !nextField(&cursor, end, ',', &distance) || !readNumber(distance, 10000, &meters) ||
      !nextField(&cursor, end, ',', &state) || state.length != 1 ||
      !nextField(&cursor, end, ',', &count) || !readNumber(count, UINT8_MAX, &openCourts) ||
      !nextField(&cursor, end, ',', &price)) {
    return false;
  }
  const Field capture = {cursor, static_cast<size_t>(end - cursor)};
  const char mark = state.text[0];
  if (mark != 'F' && mark != 'H' && mark != 'N' && mark != 'U') {
    return false;
  }
  if ((mark == 'F') != (openCourts > 0)) {
    return false;
  }
  venue->priceFen = -1;
  if (!equals(price, "-")) {
    uint32_t fen;
    if (mark != 'F' || !readNumber(price, INT32_MAX, &fen)) {
      return false;
    }
    venue->priceFen = static_cast<int32_t>(fen);
  }
  if (mark == 'U') {
    if (!equals(capture, "-")) {
      return false;
    }
  } else if (capture.length == 19 && validTimestamp(capture.text)) {
    memcpy(venue->capturedAt, capture.text, capture.length);
  } else {
    return false;
  }
  memcpy(venue->name, name.text, name.length);
  venue->distanceMeters = static_cast<uint16_t>(meters);
  venue->count = static_cast<uint8_t>(openCourts);
  venue->state = mark;
  return true;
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

static void drawVenue(lv_obj_t *page, const Venue &venue, int y) {
  constexpr int kLeft = kCardX + 10;
  constexpr int kRight = kCardX + kCardWidth - 11;
  constexpr int kCaptureWidth = 128;
  constexpr int kCaptureX = kRight - kCaptureWidth;
  constexpr int kPriceX = kLeft + 111;
  constexpr int kPriceWidth = kCaptureX - kPriceX - 3;
  fill(page, kCardX, y, kCardWidth, kCardHeight, true);
  fill(page, kCardX + 2, y + 2, kCardWidth - 4, kCardHeight - 4, false);
  addText(page, venue.name, kLeft, y + 4, 279, &rlcd_chinese_20,
          LV_TEXT_ALIGN_LEFT, false, true);

  const unsigned tenthsKm = (venue.distanceMeters + 50) / 100;
  char distance[12];
  snprintf(distance, sizeof(distance), "%u.%u KM", tenthsKm / 10, tenthsKm % 10);
  addText(page, distance, kRight - 70, y + 10, 70, &lv_font_montserrat_12, LV_TEXT_ALIGN_RIGHT, false, true);

  char state[16];
  const bool full = venue.state == 'F';
  if (full) {
    snprintf(state, sizeof(state), "%u OPEN", static_cast<unsigned>(venue.count));
    fill(page, kLeft, y + 34, 104, 23, true);
  } else {
    snprintf(state, sizeof(state), "%s", venue.state == 'H' ? "1H OPEN" :
                                        venue.state == 'N' ? "NO OPEN" : "UNKNOWN");
  }
  addText(page, state, kLeft + 5, y + 36, 99, &lv_font_montserrat_16, LV_TEXT_ALIGN_LEFT, full, true);

  if (venue.priceFen >= 0) {
    char price[28];
    const long yuan = static_cast<long>(venue.priceFen / 100);
    const long fen = static_cast<long>(venue.priceFen % 100);
    if (fen == 0) {
      snprintf(price, sizeof(price), "FROM CNY %ld", yuan);
    } else {
      snprintf(price, sizeof(price), "FROM CNY %ld.%02ld", yuan, fen);
    }
    const char *priceLabel = price;
    if (lv_text_get_width(price, strlen(price), &lv_font_montserrat_12, 0) > kPriceWidth) {
      priceLabel += sizeof("FROM ") - 1;
    }
    addText(page, priceLabel, kPriceX, y + 39, kPriceWidth, &lv_font_montserrat_12,
            LV_TEXT_ALIGN_LEFT, false, true);
  }

  char captured[24] = "CAP --";
  if (venue.capturedAt[0] != '\0') {
    snprintf(captured, sizeof(captured), "CAP %.2s/%.2s %.8s",
             venue.capturedAt + 5, venue.capturedAt + 8, venue.capturedAt + 11);
  }
  addText(page, captured, kCaptureX, y + 39, kCaptureWidth, &lv_font_montserrat_12,
          LV_TEXT_ALIGN_RIGHT, false, true);
}

}  // namespace

bool parsePayload(const uint8_t *body, size_t length, Snapshot *snapshot) {
  if (body == nullptr || snapshot == nullptr || length == 0 || length > kMaxPayloadBytes ||
      body[length - 1] != '\n') {
    return false;
  }
  const char *cursor = reinterpret_cast<const char *>(body);
  const char *end = cursor + length;
  Field line;
  if (!nextField(&cursor, end, '\n', &line) || !equals(line, "TENNIS_NEAR2")) {
    return false;
  }

  Snapshot candidate = {};
  Window &window = candidate.window;
  if (!nextField(&cursor, end, '\n', &line) || line.length != 16 ||
      line.text[10] != ',' || line.text[13] != ',' || !readDate(line.text, window.date) ||
      !readTwoDigits(line.text + 11, &window.startHour) || !readTwoDigits(line.text + 14, &window.endHour) ||
      window.startHour >= window.endHour || window.endHour > 24) {
    return false;
  }
  for (size_t index = 0; index < kVenueCount; ++index) {
    if (!nextField(&cursor, end, '\n', &line) || !readVenue(line, kVenueCodes[index], &candidate.venues[index])) {
      return false;
    }
  }
  if (cursor != end) {
    return false;
  }
  *snapshot = candidate;
  return true;
}

void draw(lv_obj_t *page, const Window &window, const Snapshot &snapshot, State state) {
  lv_obj_remove_style_all(page);
  lv_obj_set_style_bg_color(page, lv_color_white(), LV_PART_MAIN);
  lv_obj_set_style_bg_opa(page, LV_OPA_COVER, LV_PART_MAIN);
  lv_obj_clear_flag(page, LV_OBJ_FLAG_SCROLLABLE);

  fill(page, 0, 0, kScreenWidth, 36, true);
  addText(page, "金桥", 14, 4, 180, &rlcd_chinese_20, LV_TEXT_ALIGN_LEFT, true, true);
  addText(page, "10 KM", 224, 9, 161, &lv_font_montserrat_16, LV_TEXT_ALIGN_RIGHT, true, true);

  addText(page, window.date, 14, 40, 165, &lv_font_montserrat_16, LV_TEXT_ALIGN_LEFT, false, true);
  char hours[16];
  snprintf(hours, sizeof(hours), "%02u:00-%02u:00", static_cast<unsigned>(window.startHour),
           static_cast<unsigned>(window.endHour));
  addText(page, hours, 203, 40, 182, &lv_font_montserrat_16, LV_TEXT_ALIGN_RIGHT, false, true);

  if (state == State::Ready) {
    for (size_t index = 0; index < kVenueCount; ++index) {
      const int y = kFirstCardY + static_cast<int>(index) * (kCardHeight + kCardGap);
      drawVenue(page, snapshot.venues[index], y);
    }
  } else {
    addText(page, state == State::Loading ? "LOADING" : "UNAVAILABLE", 14, 150, 372,
            &lv_font_montserrat_16, LV_TEXT_ALIGN_CENTER, false, true);
  }

  fill(page, 0, kFooterY, kScreenWidth, 30, true);
  fill(page, 199, 277, 2, 16, false);
  addText(page, "TAP REFRESH", 14, 277, 173, &lv_font_montserrat_14, LV_TEXT_ALIGN_CENTER, true, true);
  addText(page, "HOLD BACK", 212, 277, 173, &lv_font_montserrat_14, LV_TEXT_ALIGN_CENTER, true, true);
}

}  // namespace tennis_nearby
