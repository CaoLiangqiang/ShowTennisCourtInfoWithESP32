#pragma once

#include <stddef.h>
#include <stdint.h>

#include "lvgl.h"

namespace tennis_nearby {

constexpr const char *kVenueCodes[] = {"GREEN", "SECOND", "THIRD"};
constexpr size_t kVenueCount = sizeof(kVenueCodes) / sizeof(kVenueCodes[0]);

struct Window {
  char date[11];
  uint8_t startHour;
  uint8_t endHour;
};

struct Venue {
  char name[49];
  uint16_t distanceMeters;
  char state;
  uint8_t count;
  int32_t priceFen;
  char capturedAt[20];
};

struct Snapshot {
  Window window;
  Venue venues[kVenueCount];
};

enum class State : uint8_t { Loading, Ready, Error };

bool parsePayload(const uint8_t *body, size_t length, Snapshot *snapshot);
void draw(lv_obj_t *page, const Window &window, const Snapshot &snapshot, State state);

}  // namespace tennis_nearby
