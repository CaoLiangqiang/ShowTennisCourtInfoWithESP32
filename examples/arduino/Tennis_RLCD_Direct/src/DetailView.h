#pragma once

#include <stddef.h>
#include <stdint.h>

#include "lvgl.h"

namespace tennis_detail {

constexpr int kDayHours = 24;
constexpr int kMaxCourts = 3;
constexpr int32_t kUnknown = -3;
constexpr int32_t kSold = -2;
constexpr int32_t kAvailable = -1;

struct Window {
  char date[11];
  uint8_t startHour;
  uint8_t endHour;
};

struct Court {
  uint8_t court;
  int32_t hours[kDayHours];
};

struct Snapshot {
  Window window;
  char capturedAt[20];
  uint8_t count;
  Court courts[kMaxCourts];
};

enum class State : uint8_t { Loading, Ready, Error };

bool parsePayload(const uint8_t *body, size_t length, Snapshot *snapshot);
void draw(lv_obj_t *page, const Window &request, const Snapshot &snapshot, State state,
          int index, bool settingsSelected);

}  // namespace tennis_detail
