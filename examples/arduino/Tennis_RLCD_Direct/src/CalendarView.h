#pragma once

#include <stddef.h>
#include <stdint.h>

#include "lvgl.h"

namespace tennis_calendar {

constexpr int kCalendarDays = 14;

enum class Mark : uint8_t { Blank, Full, Hour, None };

struct Entry {
  Mark mark = Mark::Blank;
  char capturedAt[20] = {};
};

struct Snapshot {
  bool valid = false;
  uint16_t anchorYear = 0;
  uint8_t anchorMonth = 0;
  uint8_t anchorDay = 0;
  uint8_t anchorWeekday = 0;
  uint8_t startHour = 0;
  uint8_t endHour = 0;
  Entry days[kCalendarDays] = {};
};

bool parsePayload(const uint8_t *body, size_t length, Snapshot *snapshot);
void initializeIcons();
void draw(lv_obj_t *page, const Snapshot &snapshot, int focusedOffset);
void drawSettings(lv_obj_t *page, uint8_t startHour, uint8_t endHour, bool editingEnd, bool saveError);
int normalizeFocus(const Snapshot &snapshot, int requestedOffset);
int nextFocus(const Snapshot &snapshot, int currentOffset);
bool dateForOffset(const Snapshot &snapshot, int offset, char *out, size_t outSize);
int focusForDate(const Snapshot &snapshot, const char *date);
const char *weekdayLabel(const char *date);
void captureForOffset(const Snapshot &snapshot, int offset, char *out, size_t outSize);

}  // namespace tennis_calendar
