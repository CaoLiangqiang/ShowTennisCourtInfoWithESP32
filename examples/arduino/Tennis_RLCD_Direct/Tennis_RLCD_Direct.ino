#include <Arduino.h>
#include <atomic>
#include <esp_heap_caps.h>
#include <freertos/task.h>
#include <HTTPClient.h>
#include <Preferences.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>

#include "display_bsp.h"
#include "src/app_bsp/lvgl_bsp.h"
#include "src/CalendarView.h"
#include "src/DetailView.h"
#include "src/NearbyView.h"
#if __has_include("VoiceRecorder.h")
#include "VoiceRecorder.h"
#define TENNIS_WITH_VOICE 1
#endif

extern "C" {
LV_FONT_DECLARE(rlcd_chinese_20)
}

namespace {

constexpr int kScreenWidth = 400;
constexpr int kScreenHeight = 300;
constexpr int kKeyPin = 18;
constexpr int kQrArea = 240;
constexpr int kQuietModules = 4;
constexpr size_t kMaxConfigBytes = 3000;
constexpr size_t kMaxResponseBytes = 900;
constexpr size_t kMaxCommandBytes = 48;
constexpr int kMinQrModules = 21;
constexpr int kMaxQrModules = 69;
constexpr size_t kMaxQrFrameBytes = kMaxQrModules * ((kMaxQrModules + 7) / 8);
constexpr uint32_t kSerialFrameTimeoutMs = 5000;
constexpr uint32_t kWiFiConnectTimeoutMs = 15000;
constexpr uint32_t kWiFiRetryMs = 5000;
constexpr uint32_t kNormalPollIntervalMs = 15000;
constexpr uint32_t kRecoveryPollIntervalMs = 4000;
constexpr uint32_t kHttpTimeoutMs = 8000;
constexpr uint32_t kBodyIdleTimeoutMs = 750;
constexpr uint32_t kKeyDebounceMs = 25;
constexpr uint32_t kKeyHoldMs = 700;
constexpr char kPreferencesNamespace[] = "tennis";
constexpr char kPreferencesKey[] = "packed";
constexpr char kRangeKey[] = "timeRange";

static DisplayPort rlcd(12, 11, 5, 40, 41, kScreenWidth, kScreenHeight);
static Preferences preferences;
static lv_obj_t *page = nullptr;
static lv_image_dsc_t qrImage = {};

enum class UiState {
  WaitingConfig,
  ConnectingWiFi,
  ConnectingServer,
  NoData,
  WaitLogin,
  WaitStock,
  Unavailable,
  Data,
};
enum class RxMode { Line, DiscardLine, ConfigFrame };
enum class RangePage { Calendar, Detail, Nearby, Start, End };
enum class DetailCard { Court, Nearby, Settings };

struct TimeRange {
  uint8_t start;
  uint8_t end;

  bool valid() const { return start < end && end <= 24; }
};

struct Config {
  char *ssid = nullptr;
  char *password = nullptr;
  char *endpoint = nullptr;
  char *bearerToken = nullptr;
  char *caCert = nullptr;
};

struct SnapshotPoll {
  char credentials[kMaxConfigBytes + 1];
  uint32_t timeoutMs;
  uint32_t networkGeneration;
  TimeRange range;
  char detailDate[11];
  bool nearby;
  int status;
  const char *error;
  bool oversizedResponse;
  size_t length;
  uint8_t body[kMaxResponseBytes];
#ifdef TENNIS_WITH_VOICE
  const uint8_t *audio;
  size_t audioLength;
#endif
};

static UiState uiState = UiState::WaitingConfig;
static bool hasCalendar = false;
static bool configLoaded = false;
static bool wifiStarted = false;
static bool wasConnected = false;
static bool pendingImmediatePoll = false;
static uint32_t wifiAttemptAt = 0;
static uint32_t wifiRetryAt = 0;
static uint32_t lastPollAt = 0;
static TaskHandle_t snapshotTask = nullptr;
static SnapshotPoll snapshotPoll = {};
static std::atomic<bool> snapshotReady{false};
static bool snapshotInFlight = false;
static uint32_t networkGeneration = 0;
static uint32_t calendarHash = 0;
static size_t calendarLength = 0;
static tennis_calendar::Snapshot calendarSnapshot = {};
static int focusedOffset = -1;
static char previousRangeDate[11] = {};
static TimeRange monitoredRange = {};
static TimeRange draftRange = {6, 7};
static RangePage rangePage = RangePage::Start;
static bool rangeSaveError = false;
static tennis_detail::Window detailWindow = {};
static tennis_detail::Snapshot detailSnapshot = {};
static tennis_detail::State detailState = tennis_detail::State::Loading;
static uint32_t detailHash = 0;
static size_t detailLength = 0;
static int detailIndex = 0;
static DetailCard detailCard = DetailCard::Court;
static tennis_nearby::Window nearbyWindow = {};
static tennis_nearby::Snapshot nearbySnapshot = {};
static tennis_nearby::State nearbyState = tennis_nearby::State::Loading;
static uint32_t nearbyHash = 0;
static size_t nearbyLength = 0;

#ifdef TENNIS_WITH_VOICE
constexpr int kVoicePin = 0;
constexpr uint16_t kVoiceReadTimeoutMs = 18000;
enum class VoicePage { Idle, Record, Send, Confirm, Error };
enum class VoiceTarget { Green, Nearby };
static VoicePage voicePage = VoicePage::Idle;
static VoiceTarget spokenTarget = VoiceTarget::Green;
static bool pendingVoiceUpload = false;
static char spokenDate[11] = {};
static const char *spokenWeekday = nullptr;
static TimeRange spokenRange = {};
static TimeRange temporaryRange = {};
static const char *voiceErrorLabel = nullptr;
static const char *voiceErrorDetail = nullptr;
#endif

static TimeRange viewRange() {
#ifdef TENNIS_WITH_VOICE
  if (temporaryRange.valid()) {
    return temporaryRange;
  }
#endif
  return monitoredRange;
}

static Config config;
static char packedConfig[kMaxConfigBytes + 1] = {};
static char configValidation[kMaxConfigBytes + 1] = {};
static uint8_t qrRows[kMaxQrFrameBytes] = {};
static uint16_t *qrPixels = nullptr;
static int qrModules = 0;
static int qrSize = 0;
static uint32_t qrExpiresAt = 0;

static RxMode rxMode = RxMode::Line;
static char commandBuffer[kMaxCommandBytes + 1] = {};
static size_t commandLength = 0;
static uint8_t configFrame[kMaxConfigBytes + 1] = {};
static size_t configExpectedBytes = 0;
static size_t configReceivedBytes = 0;
static uint32_t frameStartedAt = 0;

static void flushDisplay(lv_display_t *display, const lv_area_t *area, uint8_t *colorMap) {
  const auto *pixel = reinterpret_cast<const uint16_t *>(colorMap);
  for (int y = area->y1; y <= area->y2; ++y) {
    for (int x = area->x1; x <= area->x2; ++x) {
      rlcd.RLCD_SetPixel(x, y, *pixel < 0x7fff ? ColorBlack : ColorWhite);
      ++pixel;
    }
  }
  rlcd.RLCD_Display();
  lv_display_flush_ready(display);
}

static void preparePage() {
  lv_obj_remove_style_all(page);
  lv_obj_set_style_bg_color(page, lv_color_white(), LV_PART_MAIN);
  lv_obj_set_style_bg_opa(page, LV_OPA_COVER, LV_PART_MAIN);
  lv_obj_clear_flag(page, LV_OBJ_FLAG_SCROLLABLE);
}

static void drawBar(int y, int height) {
  lv_obj_t *bar = lv_obj_create(page);
  lv_obj_remove_style_all(bar);
  lv_obj_set_pos(bar, 0, y);
  lv_obj_set_size(bar, kScreenWidth, height);
  lv_obj_set_style_bg_color(bar, lv_color_black(), LV_PART_MAIN);
  lv_obj_set_style_bg_opa(bar, LV_OPA_COVER, LV_PART_MAIN);
}

static void addLabel(const char *text, int x, int y, int width,
                     lv_text_align_t alignment = LV_TEXT_ALIGN_LEFT, bool whiteText = false) {
  lv_obj_t *label = lv_label_create(page);
  lv_obj_set_pos(label, x, y);
  lv_obj_set_width(label, width);
  lv_label_set_long_mode(label, LV_LABEL_LONG_MODE_CLIP);
  lv_obj_set_style_text_font(label, &rlcd_chinese_20, LV_PART_MAIN);
  lv_obj_set_style_text_align(label, alignment, LV_PART_MAIN);
  lv_obj_set_style_text_color(label, whiteText ? lv_color_white() : lv_color_black(), LV_PART_MAIN);
  lv_label_set_text(label, text);
}

static const char *waitingMessage() {
  switch (uiState) {
    case UiState::WaitingConfig:
      return "配网等待";
    case UiState::ConnectingWiFi:
      return "连接 Wi-Fi";
    case UiState::ConnectingServer:
      return "连接服务器";
    case UiState::NoData:
      return "余场数据未取得";
    case UiState::WaitLogin:
      return "等待手机微信扫码";
    case UiState::WaitStock:
      return "微信已登录，等待采集";
    case UiState::Unavailable:
      return "服务暂不可用，正在重试";
    default:
      return "余场数据未取得";
  }
}

static void drawWaitingPage() {
  preparePage();
  drawBar(0, 38);
  addLabel("网球余场", 16, 8, 190, LV_TEXT_ALIGN_LEFT, true);
  addLabel("Wi-Fi 直连", 244, 8, 140, LV_TEXT_ALIGN_RIGHT, true);
  addLabel(waitingMessage(), 16, 86, 368);
  addLabel("Wi-Fi 直连 HTTPS 快照", 16, 232, 368);
  if (configLoaded && monitoredRange.valid()) {
    addLabel("HOLD SET", 220, 274, 164, LV_TEXT_ALIGN_RIGHT);
  }
}

static void drawQrPage() {
  preparePage();
  drawBar(0, 32);
  addLabel("扫码登录", 16, 6, 180, LV_TEXT_ALIGN_LEFT, true);
  addLabel("手机微信确认", 226, 6, 158, LV_TEXT_ALIGN_RIGHT, true);

  lv_obj_t *image = lv_image_create(page);
  lv_image_set_src(image, &qrImage);
  lv_obj_set_pos(image, (kScreenWidth - qrSize) / 2, 35 + (kQrArea - qrSize) / 2);
  addLabel("Wi-Fi 直连 HTTPS", 16, 278, 368, LV_TEXT_ALIGN_CENTER);
}

static void drawNearbyEntry() {
  preparePage();
  drawBar(0, 36);
  addLabel("NEAR", 16, 7, 125, LV_TEXT_ALIGN_LEFT, true);
  addLabel("金桥 10 KM", 16, 98, 368, LV_TEXT_ALIGN_CENTER);
  addLabel(detailWindow.date, 16, 145, 368, LV_TEXT_ALIGN_CENTER);
  addLabel("TAP SET", 16, 272, 160);
  addLabel("HOLD OPEN", 212, 272, 172, LV_TEXT_ALIGN_RIGHT);
}

#ifdef TENNIS_WITH_VOICE
static void drawVoiceRect(int x, int y, int width, int height, bool white = false) {
  lv_obj_t *rect = lv_obj_create(page);
  lv_obj_remove_style_all(rect);
  lv_obj_set_pos(rect, x, y);
  lv_obj_set_size(rect, width, height);
  lv_obj_set_style_bg_color(rect, white ? lv_color_white() : lv_color_black(), LV_PART_MAIN);
  lv_obj_set_style_bg_opa(rect, LV_OPA_COVER, LV_PART_MAIN);
  lv_obj_clear_flag(rect, LV_OBJ_FLAG_SCROLLABLE);
}

static void drawScoreDigit(uint8_t digit, int x, int y, bool white) {
  // Segment order is top, upper right, lower right, bottom, lower left, upper left, middle.
  static constexpr uint8_t masks[] = {0x3f, 0x06, 0x5b, 0x4f, 0x66, 0x6d, 0x7d, 0x07, 0x7f, 0x6f};
  static constexpr uint8_t segments[][4] = {
      {4, 0, 19, 6}, {21, 7, 6, 26}, {21, 41, 6, 26}, {4, 68, 19, 6},
      {0, 41, 6, 26}, {0, 7, 6, 26}, {4, 34, 19, 6}};
  for (size_t i = 0; i < sizeof(segments) / sizeof(segments[0]); ++i) {
    if ((masks[digit] & (1u << i)) != 0) {
      const auto &segment = segments[i];
      drawVoiceRect(x + segment[0], y + segment[1], segment[2], segment[3], white);
    }
  }
}

static void drawScorePanel(uint8_t hour, int x, bool inverse) {
  constexpr int top = 109;
  constexpr int width = 172;
  constexpr int height = 126;
  constexpr int border = 5;
  constexpr int digitY = top + 26;
  const int digitX = x + 16;
  drawVoiceRect(x, top, width, height);
  if (!inverse) {
    drawVoiceRect(x + border, top + border, width - 2 * border, height - 2 * border, true);
  }
  drawScoreDigit(hour / 10, digitX, digitY, inverse);
  drawScoreDigit(hour % 10, digitX + 34, digitY, inverse);
  drawVoiceRect(digitX + 67, digitY + 23, 6, 6, inverse);
  drawVoiceRect(digitX + 67, digitY + 45, 6, 6, inverse);
  drawScoreDigit(0, digitX + 79, digitY, inverse);
  drawScoreDigit(0, digitX + 113, digitY, inverse);
}

static void addVoicePreviewLabel(const char *text, int x, int y, int width, lv_text_align_t alignment,
                                 bool white = false) {
  addLabel(text, x, y, width, alignment, white);
  addLabel(text, x + 1, y, width, alignment, white);
}

static void drawVoicePreview() {
  constexpr int margin = 14;
  constexpr int rightPanel = 214;
  constexpr int footer = 254;
  const bool nearby = spokenTarget == VoiceTarget::Nearby;

  drawBar(0, 46);
  addVoicePreviewLabel(nearby ? "NEAR" : "GREEN", margin, 10, 121, LV_TEXT_ALIGN_LEFT, true);
  addVoicePreviewLabel(nearby ? "金桥 10 KM" : "绿茵网球中心", 153, 10, 233, LV_TEXT_ALIGN_RIGHT, true);

  addVoicePreviewLabel(spokenDate, margin, 59, 260, LV_TEXT_ALIGN_LEFT);
  drawVoiceRect(316, 52, 70, 34);
  addVoicePreviewLabel(spokenWeekday, 318, 57, 66, LV_TEXT_ALIGN_CENTER, true);
  drawVoiceRect(margin, 93, kScreenWidth - 2 * margin, 3);

  drawScorePanel(spokenRange.start, margin, false);
  drawScorePanel(spokenRange.end, rightPanel, true);
  drawVoiceRect(192, 170, 16, 4);

  drawBar(footer, 4);
  drawVoiceRect(kScreenWidth / 2, footer, kScreenWidth / 2, kScreenHeight - footer);
  addVoicePreviewLabel("TAP BACK", margin, 267, 172, LV_TEXT_ALIGN_CENTER);
  addVoicePreviewLabel("HOLD OK", rightPanel, 267, 172, LV_TEXT_ALIGN_CENTER, true);
}

static void drawVoicePage() {
  preparePage();
  if (voicePage == VoicePage::Confirm) {
    drawVoicePreview();
    return;
  }
  drawBar(0, 36);
  addLabel("VOICE", 16, 7, 130, LV_TEXT_ALIGN_LEFT, true);
  if (voicePage == VoicePage::Record) {
    const auto state = tennis_voice::captureState();
    addLabel(state == tennis_voice::CaptureState::Starting ? "MIC" :
             state == tennis_voice::CaptureState::Ready ? "RELEASE" : "REC",
             16, 122, 368, LV_TEXT_ALIGN_CENTER);
  } else if (voicePage == VoicePage::Send) {
    addLabel("WAIT", 16, 122, 368, LV_TEXT_ALIGN_CENTER);
  } else {
    addLabel(voiceErrorLabel, 16, 108, 368, LV_TEXT_ALIGN_CENTER);
    if (voiceErrorDetail != nullptr) {
      addLabel(voiceErrorDetail, 16, 146, 368, LV_TEXT_ALIGN_CENTER);
    }
    addLabel("TAP BACK", 16, 271, 150);
    addLabel("BOOT RETRY", 212, 271, 172, LV_TEXT_ALIGN_RIGHT);
  }
}
#endif

static void redrawLocked() {
  lv_obj_clean(page);
#ifdef TENNIS_WITH_VOICE
  if (voicePage != VoicePage::Idle) {
    drawVoicePage();
    lv_refr_now(lv_display_get_default());
    return;
  }
#endif
  if (qrPixels != nullptr) {
    drawQrPage();
  } else if (rangePage == RangePage::Detail) {
    if (detailCard == DetailCard::Nearby) {
      drawNearbyEntry();
    } else {
      tennis_detail::draw(page, detailWindow, detailSnapshot, detailState, detailIndex,
                          detailCard == DetailCard::Settings);
    }
  } else if (rangePage == RangePage::Nearby) {
    tennis_nearby::draw(page, nearbyWindow, nearbySnapshot, nearbyState);
  } else if (configLoaded && rangePage != RangePage::Calendar) {
    tennis_calendar::drawSettings(page, draftRange.start, draftRange.end,
                                  rangePage == RangePage::End, rangeSaveError);
  } else if (hasCalendar) {
    tennis_calendar::draw(page, calendarSnapshot, focusedOffset);
  } else {
    drawWaitingPage();
  }
  lv_refr_now(lv_display_get_default());
}

static void redraw() {
  if (Lvgl_lock(-1)) {
    redrawLocked();
    Lvgl_unlock();
  }
}

static void clearCalendarData() {
  calendarSnapshot = tennis_calendar::Snapshot{};
  hasCalendar = false;
  calendarHash = 0;
  calendarLength = 0;
}

static void clearQrLocked() {
  if (qrPixels != nullptr) {
    volatile uint16_t *pixel = qrPixels;
    const size_t pixels = static_cast<size_t>(qrSize) * qrSize;
    for (size_t i = 0; i < pixels; ++i) {
      pixel[i] = 0;
    }
    heap_caps_free(qrPixels);
    qrPixels = nullptr;
    qrImage = {};
  }
  memset(qrRows, 0, sizeof(qrRows));
  qrModules = 0;
  qrSize = 0;
  qrExpiresAt = 0;
}

static void clearQr(bool redrawPage = true) {
  if (qrPixels == nullptr) {
    return;
  }
  if (Lvgl_lock(-1)) {
    clearQrLocked();
    if (redrawPage) {
      redrawLocked();
    }
    Lvgl_unlock();
  }
}

static void setUiState(UiState state, bool eraseData = false) {
  const bool needsRedraw = (!hasCalendar && uiState != state) || (eraseData && hasCalendar);
  uiState = state;
  if (eraseData) {
    clearCalendarData();
  }
  if (needsRedraw && page != nullptr) {
    redraw();
  }
}

static void printError(const char *code) {
  Serial.print("TENNIS_ERROR ");
  Serial.println(code);
}

static bool parseUnsigned(const char *text, const char **end, size_t *value) {
  if (*text < '0' || *text > '9') {
    return false;
  }
  size_t result = 0;
  while (*text >= '0' && *text <= '9') {
    const size_t digit = static_cast<size_t>(*text - '0');
    if (result > (SIZE_MAX - digit) / 10) {
      return false;
    }
    result = result * 10 + digit;
    ++text;
  }
  *end = text;
  *value = result;
  return true;
}

static bool validUtf8(const uint8_t *bytes, size_t length, bool allowNewlines) {
  for (size_t i = 0; i < length;) {
    const uint8_t c = bytes[i];
    if (c <= 0x7f) {
      if ((c == '\n' && allowNewlines) || (c >= 0x20 && c <= 0x7e)) {
        ++i;
        continue;
      }
      return false;
    }
    if (c >= 0xc2 && c <= 0xdf && i + 1 < length && (bytes[i + 1] & 0xc0) == 0x80) {
      i += 2;
      continue;
    }
    if (c >= 0xe0 && c <= 0xef && i + 2 < length && (bytes[i + 1] & 0xc0) == 0x80 &&
        (bytes[i + 2] & 0xc0) == 0x80 && !(c == 0xe0 && bytes[i + 1] < 0xa0) &&
        !(c == 0xed && bytes[i + 1] > 0x9f)) {
      i += 3;
      continue;
    }
    if (c >= 0xf0 && c <= 0xf4 && i + 3 < length && (bytes[i + 1] & 0xc0) == 0x80 &&
        (bytes[i + 2] & 0xc0) == 0x80 && (bytes[i + 3] & 0xc0) == 0x80 &&
        !(c == 0xf0 && bytes[i + 1] < 0x90) && !(c == 0xf4 && bytes[i + 1] > 0x8f)) {
      i += 4;
      continue;
    }
    return false;
  }
  return true;
}

static bool nonEmptyUtf8(const char *value, size_t maxLength) {
  const size_t length = strlen(value);
  return length > 0 && length <= maxLength &&
         validUtf8(reinterpret_cast<const uint8_t *>(value), length, false);
}

static bool validPassword(const char *value) {
  const size_t length = strlen(value);
  if (length != 0 && (length < 8 || length > 63)) {
    return false;
  }
  for (size_t i = 0; i < length; ++i) {
    if (value[i] < 0x20 || value[i] > 0x7e) {
      return false;
    }
  }
  return true;
}

static bool validEndpoint(const char *value) {
  constexpr char kHttpsPrefix[] = "https://";
  const size_t length = strlen(value);
  if (length <= sizeof(kHttpsPrefix) - 1 || length > 512 ||
      strncmp(value, kHttpsPrefix, sizeof(kHttpsPrefix) - 1) != 0) {
    return false;
  }
  const char *host = value + sizeof(kHttpsPrefix) - 1;
  if (*host == '/' || *host == '?' || *host == '#' || *host == 0) {
    return false;
  }
  for (const char *cursor = value; *cursor != 0; ++cursor) {
    if (*cursor < 0x21 || *cursor > 0x7e) {
      return false;
    }
  }
  return true;
}

static bool validPem(const char *value) {
  const size_t length = strlen(value);
  return length > 64 && length <= 2600 &&
         strstr(value, "-----BEGIN CERTIFICATE-----") == value &&
         strstr(value, "-----END CERTIFICATE-----") != nullptr &&
         validUtf8(reinterpret_cast<const uint8_t *>(value), length, true);
}

static bool parsePackedConfig(char *packed, size_t length, Config *result) {
  if (length == 0 || length > kMaxConfigBytes || !validUtf8(reinterpret_cast<uint8_t *>(packed), length, true)) {
    return false;
  }
  char *fields[5] = {packed, nullptr, nullptr, nullptr, nullptr};
  char *cursor = packed;
  for (int i = 0; i < 4; ++i) {
    char *newline = strchr(cursor, '\n');
    if (newline == nullptr) {
      return false;
    }
    *newline = 0;
    fields[i + 1] = newline + 1;
    cursor = newline + 1;
  }
  if (!nonEmptyUtf8(fields[0], 32) || !validPassword(fields[1]) || !validEndpoint(fields[2]) ||
      !nonEmptyUtf8(fields[3], 1024) || !validPem(fields[4])) {
    return false;
  }
  *result = {fields[0], fields[1], fields[2], fields[3], fields[4]};
  return true;
}

static bool loadSavedConfig() {
  const String saved = preferences.getString(kPreferencesKey, "");
  if (saved.length() == 0 || saved.length() > kMaxConfigBytes) {
    return false;
  }
  memcpy(packedConfig, saved.c_str(), saved.length());
  packedConfig[saved.length()] = 0;
  Config parsed;
  if (!parsePackedConfig(packedConfig, saved.length(), &parsed)) {
    memset(packedConfig, 0, sizeof(packedConfig));
    return false;
  }
  config = parsed;
  configLoaded = true;
  return true;
}

static void loadSavedRange() {
  if (!preferences.isKey(kRangeKey)) {
    return;
  }
  const uint16_t packedRange = preferences.getUShort(kRangeKey);
  const TimeRange saved = {static_cast<uint8_t>(packedRange >> 8), static_cast<uint8_t>(packedRange)};
  if (saved.valid()) {
    monitoredRange = saved;
    rangePage = RangePage::Calendar;
  }
}

static bool saveConfigFrame() {
  if (configExpectedBytes == 0 || configExpectedBytes > kMaxConfigBytes) {
    return false;
  }
  configFrame[configExpectedBytes] = 0;
  memcpy(configValidation, configFrame, configExpectedBytes + 1);
  Config parsed;
  if (!parsePackedConfig(configValidation, configExpectedBytes, &parsed)) {
    memset(configValidation, 0, sizeof(configValidation));
    return false;
  }
  memset(configValidation, 0, sizeof(configValidation));
  const size_t written = preferences.putString(kPreferencesKey, reinterpret_cast<const char *>(configFrame));
  if (written != configExpectedBytes) {
    return false;
  }
  const String verified = preferences.getString(kPreferencesKey, "");
  if (verified.length() != configExpectedBytes ||
      memcmp(verified.c_str(), configFrame, configExpectedBytes) != 0) {
    return false;
  }
  memset(packedConfig, 0, sizeof(packedConfig));
  memcpy(packedConfig, configFrame, configExpectedBytes);
  if (!parsePackedConfig(packedConfig, configExpectedBytes, &config)) {
    return false;
  }
  configLoaded = true;
  return true;
}

static bool validQrModules(uint32_t modules) {
  return modules >= kMinQrModules && modules <= kMaxQrModules && (modules % 4) == 1;
}

static uint32_t hashResponse(const uint8_t *body, size_t length) {
  uint32_t hash = 2166136261u;
  for (size_t i = 0; i < length; ++i) {
    hash ^= body[i];
    hash *= 16777619u;
  }
  return hash;
}

static bool installCalendarResponse(const uint8_t *body, size_t length, bool *changed) {
  *changed = false;
  tennis_calendar::Snapshot candidate = {};
  const TimeRange range = viewRange();
  if (!tennis_calendar::parsePayload(body, length, &candidate) ||
      candidate.startHour != range.start || candidate.endHour != range.end) {
    return false;
  }
  const uint32_t hash = hashResponse(body, length);
  if (hasCalendar && calendarLength == length && calendarHash == hash) {
    return true;
  }
  char previousFocusDate[11] = {};
  if (hasCalendar && focusedOffset >= 0) {
    tennis_calendar::dateForOffset(calendarSnapshot, focusedOffset, previousFocusDate,
                                   sizeof(previousFocusDate));
  } else if (previousRangeDate[0] != 0) {
    memcpy(previousFocusDate, previousRangeDate, sizeof(previousFocusDate));
  }
  calendarSnapshot = candidate;
  hasCalendar = true;
  calendarHash = hash;
  calendarLength = length;
  focusedOffset = tennis_calendar::focusForDate(calendarSnapshot, previousFocusDate);
  focusedOffset = tennis_calendar::normalizeFocus(calendarSnapshot, focusedOffset);
  if (focusedOffset >= 0) {
    previousRangeDate[0] = 0;
  }
  *changed = true;
  return true;
}

static bool qrPaddingIsClear(const uint8_t *frame, uint32_t modules) {
  const size_t rowBytes = (modules + 7) / 8;
  const int remainder = modules % 8;
  if (remainder == 0) {
    return true;
  }
  const uint8_t unusedMask = static_cast<uint8_t>((1u << (8 - remainder)) - 1u);
  for (uint32_t row = 0; row < modules; ++row) {
    if ((frame[row * rowBytes + rowBytes - 1] & unusedMask) != 0) {
      return false;
    }
  }
  return true;
}

static bool installQrResponse(const uint8_t *body, size_t length) {
  constexpr char kPrefix[] = "TENNIS_QR ";
  if (length <= sizeof(kPrefix) || memcmp(body, kPrefix, sizeof(kPrefix) - 1) != 0) {
    return false;
  }
  const uint8_t *newline = static_cast<const uint8_t *>(
      memchr(body + sizeof(kPrefix) - 1, '\n', length - (sizeof(kPrefix) - 1)));
  if (newline == nullptr) {
    return false;
  }
  char header[32] = {};
  const size_t headerLength = static_cast<size_t>(newline - body);
  if (headerLength >= sizeof(header)) {
    return false;
  }
  memcpy(header, body, headerLength);
  const char *cursor = header + sizeof(kPrefix) - 1;
  const char *end = nullptr;
  size_t modules = 0;
  size_t ttlMs = 0;
  if (!parseUnsigned(cursor, &end, &modules) || *end != ' ' ||
      !parseUnsigned(end + 1, &end, &ttlMs) || *end != 0 || !validQrModules(modules) ||
      ttlMs < 1 || ttlMs > 45000) {
    return false;
  }
  const size_t frameLength = modules * ((modules + 7) / 8);
  const uint8_t *frame = newline + 1;
  if (length - headerLength - 1 != frameLength || !qrPaddingIsClear(frame, modules)) {
    return false;
  }
  if (qrPixels != nullptr && qrModules == static_cast<int>(modules) &&
      memcmp(qrRows, frame, frameLength) == 0) {
    qrExpiresAt = millis() + static_cast<uint32_t>(ttlMs);
    return true;
  }

  const int modulePixels = kQrArea / (static_cast<int>(modules) + 2 * kQuietModules);
  if (modulePixels <= 0) {
    return false;
  }
  const int size = (static_cast<int>(modules) + 2 * kQuietModules) * modulePixels;
  const size_t pixelCount = static_cast<size_t>(size) * size;
  auto *newPixels = static_cast<uint16_t *>(
      heap_caps_malloc(pixelCount * sizeof(uint16_t), MALLOC_CAP_SPIRAM));
  if (newPixels == nullptr) {
    return false;
  }
  memset(newPixels, 0xff, pixelCount * sizeof(uint16_t));
  const size_t rowBytes = (modules + 7) / 8;
  for (size_t row = 0; row < modules; ++row) {
    for (size_t col = 0; col < modules; ++col) {
      if ((frame[row * rowBytes + col / 8] & (0x80 >> (col % 8))) == 0) {
        continue;
      }
      const int x = (static_cast<int>(col) + kQuietModules) * modulePixels;
      const int y = (static_cast<int>(row) + kQuietModules) * modulePixels;
      for (int dy = 0; dy < modulePixels; ++dy) {
        memset(newPixels + (y + dy) * size + x, 0, modulePixels * sizeof(uint16_t));
      }
    }
  }
  if (!Lvgl_lock(-1)) {
    heap_caps_free(newPixels);
    return false;
  }
  clearCalendarData();
  clearQrLocked();
  memcpy(qrRows, frame, frameLength);
  qrModules = static_cast<int>(modules);
  qrSize = size;
  qrPixels = newPixels;
  qrExpiresAt = millis() + static_cast<uint32_t>(ttlMs);
  qrImage.header.magic = LV_IMAGE_HEADER_MAGIC;
  qrImage.header.cf = LV_COLOR_FORMAT_RGB565;
  qrImage.header.w = qrSize;
  qrImage.header.h = qrSize;
  qrImage.header.stride = qrSize * sizeof(uint16_t);
  qrImage.data_size = pixelCount * sizeof(uint16_t);
  qrImage.data = reinterpret_cast<const uint8_t *>(qrPixels);
  uiState = UiState::WaitLogin;
  redrawLocked();
  Lvgl_unlock();
  return true;
}

static void beginWiFi() {
  if (!configLoaded) {
    return;
  }
  WiFi.mode(WIFI_STA);
  WiFi.begin(config.ssid, config.password);
  wifiStarted = true;
  wifiAttemptAt = millis();
  setUiState(UiState::ConnectingWiFi, true);
}

static bool bodyEquals(const uint8_t *body, size_t length, const char *text) {
  const size_t textLength = strlen(text);
  return length == textLength && memcmp(body, text, length) == 0;
}

static void showRecoveryState(UiState state) {
  const bool hadQr = qrPixels != nullptr;
  const bool stateChanged = uiState != state;
  clearQr(false);
  setUiState(state, true);
  if (hadQr && !stateChanged) {
    redraw();
  }
}

static uint32_t currentHttpTimeoutMs() {
  if (qrPixels == nullptr) {
    return kHttpTimeoutMs;
  }
  const uint32_t now = millis();
  if (static_cast<int32_t>(now - qrExpiresAt) >= 0) {
    return 1;
  }
  const uint32_t remaining = qrExpiresAt - now;
  return remaining > 250 ? min(kHttpTimeoutMs, remaining - 250) : 1;
}

static void fetchSnapshot(SnapshotPoll &poll) {
  const char *endpoint = poll.credentials;
  const char *token = endpoint + strlen(endpoint) + 1;
  const char *certificate = token + strlen(token) + 1;
  WiFiClientSecure client;
  client.setCACert(certificate);
  client.setTimeout(poll.timeoutMs);
  client.setHandshakeTimeout((poll.timeoutMs + 999) / 1000);

  HTTPClient http;
  http.useHTTP10(true);
  http.setConnectTimeout(poll.timeoutMs);
  http.setTimeout(poll.timeoutMs);
  if (!http.begin(client, endpoint)) {
    poll.error = "HTTPS_BEGIN";
    return;
  }
  http.addHeader("Authorization", String("Bearer ") + token);
  http.addHeader("X-Tennis-Display", "1");
#ifdef TENNIS_WITH_VOICE
  if (poll.audioLength != 0) {
    http.setTimeout(kVoiceReadTimeoutMs);
    http.addHeader("Content-Type", "application/octet-stream");
    http.addHeader("X-Tennis-Voice", "1");
    poll.status = http.POST(const_cast<uint8_t *>(poll.audio), poll.audioLength);
  } else
#endif
  {
    char calendarHeader[20];
    if (poll.detailDate[0] != 0) {
      snprintf(calendarHeader, sizeof(calendarHeader), "%c,%s,%02u,%02u", poll.nearby ? '6' : '4', poll.detailDate,
               poll.range.start, poll.range.end);
    } else {
      snprintf(calendarHeader, sizeof(calendarHeader), "2,%02u,%02u", poll.range.start, poll.range.end);
    }
    http.addHeader("X-Tennis-Calendar", calendarHeader);
    if (poll.nearby) {
      const char *responseHeaders[] = {"X-Tennis-Calendar"};
      http.collectHeaders(responseHeaders, 1);
    }
    poll.status = http.GET();
    if (poll.nearby && poll.status == HTTP_CODE_OK && http.header("X-Tennis-Calendar") != calendarHeader) {
      poll.error = "HTTP_NEAR_SELECTOR";
      http.end();
      return;
    }
  }
  if (poll.status <= 0) {
    poll.error = "HTTPS_REQUEST";
  }
  if (poll.status != HTTP_CODE_OK) {
    http.end();
    return;
  }

  const int contentLength = http.getSize();
  if (contentLength > static_cast<int>(sizeof(poll.body))) {
    poll.oversizedResponse = true;
    poll.error = "HTTP_BODY_SIZE";
    http.end();
    return;
  }

  WiFiClient *stream = http.getStreamPtr();
  uint32_t lastByteAt = millis();
  bool tooLarge = false;
  bool complete = false;
  while (!tooLarge && !complete) {
    while (stream->available() > 0) {
      if (poll.length == sizeof(poll.body)) {
        tooLarge = true;
        break;
      }
      const int byte = stream->read();
      if (byte < 0) {
        break;
      }
      poll.body[poll.length++] = static_cast<uint8_t>(byte);
      lastByteAt = millis();
    }
    if (contentLength >= 0 && poll.length == static_cast<size_t>(contentLength)) {
      complete = true;
      break;
    }
    if (millis() - lastByteAt >= min(kBodyIdleTimeoutMs, poll.timeoutMs)) {
      complete = contentLength < 0;
      break;
    }
    delay(2);
  }
  http.end();

  if (tooLarge || !complete) {
    poll.error = tooLarge ? "HTTP_BODY_SIZE" : "HTTP_BODY_TIMEOUT";
  }
}

static void fetchSnapshots(void *) {
  for (;;) {
    ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
#ifdef TENNIS_WITH_VOICE
    const uint32_t startedAt = millis();
#endif
    fetchSnapshot(snapshotPoll);
#ifdef TENNIS_WITH_VOICE
    if (snapshotPoll.audioLength != 0) {
      const uint32_t elapsedMs = millis() - startedAt;
      Serial.printf("TENNIS_VOICE TIMING HTTP %d PCM %u MS %lu BODY %u\n", snapshotPoll.status,
                    static_cast<unsigned>(snapshotPoll.audioLength), static_cast<unsigned long>(elapsedMs),
                    static_cast<unsigned>(snapshotPoll.length));
    }
#endif
    memset(snapshotPoll.credentials, 0, sizeof(snapshotPoll.credentials));
    snapshotReady.store(true, std::memory_order_release);
  }
}

static void applySnapshot(const SnapshotPoll &poll) {
  if (poll.status > 0) {
    Serial.print("TENNIS_HTTP ");
    Serial.println(poll.status);
  }
  if (poll.error != nullptr || poll.status != HTTP_CODE_OK) {
    if (poll.error != nullptr) {
      printError(poll.error);
    }
    const bool unavailable = poll.oversizedResponse || (poll.status > 0 && poll.status != HTTP_CODE_OK);
    showRecoveryState(unavailable ? UiState::Unavailable : UiState::NoData);
    return;
  }
  const uint8_t *body = poll.body;
  const size_t received = poll.length;
  if (received >= 10 && memcmp(body, "TENNIS_QR ", 10) == 0) {
    if (!installQrResponse(body, received)) {
      printError("QR_PAYLOAD");
      showRecoveryState(UiState::Unavailable);
    }
    return;
  }
  constexpr char kCalendarPrefix[] = "TENNIS_CAL2\n";
  if (received >= sizeof(kCalendarPrefix) - 1 &&
      memcmp(body, kCalendarPrefix, sizeof(kCalendarPrefix) - 1) == 0) {
    bool changed = false;
    if (!installCalendarResponse(body, received, &changed)) {
      printError("CAL_PAYLOAD");
      showRecoveryState(UiState::Unavailable);
      return;
    }
    const bool hadQr = qrPixels != nullptr;
    clearQr(false);
    const bool needsRedraw = changed || hadQr || uiState != UiState::Data;
    uiState = UiState::Data;
    if (needsRedraw) {
      redraw();
    }
    return;
  }
  if (bodyEquals(body, received, "TENNIS_WAIT_LOGIN\n")) {
    showRecoveryState(UiState::WaitLogin);
    return;
  }
  if (bodyEquals(body, received, "TENNIS_WAIT_STOCK\n")) {
    showRecoveryState(UiState::WaitStock);
    return;
  }
  if (bodyEquals(body, received, "TENNIS_UNAVAILABLE\n")) {
    showRecoveryState(UiState::Unavailable);
    return;
  }
  printError("HTTP_BODY_FORMAT");
  showRecoveryState(UiState::Unavailable);
}

static bool isRecoveryReply(const SnapshotPoll &poll) {
  return (poll.length >= 10 && memcmp(poll.body, "TENNIS_QR ", 10) == 0) ||
      bodyEquals(poll.body, poll.length, "TENNIS_WAIT_LOGIN\n") ||
      bodyEquals(poll.body, poll.length, "TENNIS_WAIT_STOCK\n");
}

static void applyDetail(const SnapshotPoll &poll) {
  Serial.printf("TENNIS_DETAIL_HTTP %d\n", poll.status);
  if (poll.error == nullptr && poll.status == HTTP_CODE_OK) {
    const auto *body = poll.body;
    if (isRecoveryReply(poll)) {
      detailSnapshot = {};
      detailState = tennis_detail::State::Loading;
      applySnapshot(poll);
      return;
    }

    tennis_detail::Snapshot candidate = {};
    if (tennis_detail::parsePayload(body, poll.length, &candidate) &&
        strcmp(candidate.window.date, detailWindow.date) == 0 &&
        candidate.window.startHour == detailWindow.startHour &&
        candidate.window.endHour == detailWindow.endHour) {
      const uint32_t hash = hashResponse(body, poll.length);
      const bool needsRedraw = detailState != tennis_detail::State::Ready ||
          qrPixels != nullptr || detailHash != hash || detailLength != poll.length;
      const uint8_t previousCourt = detailIndex < detailSnapshot.count ? detailSnapshot.courts[detailIndex].court : 0;
      clearQr(false);
      detailSnapshot = candidate;
      detailState = tennis_detail::State::Ready;
      detailHash = hash;
      detailLength = poll.length;
      detailIndex = 0;
      for (int index = 0; index < detailSnapshot.count; ++index) {
        if (detailSnapshot.courts[index].court == previousCourt) {
          detailIndex = index;
          break;
        }
      }
      if (needsRedraw) {
        redraw();
      }
      return;
    }
  }
  detailSnapshot = {};
  detailState = tennis_detail::State::Error;
  redraw();
}

static void applyNearby(const SnapshotPoll &poll) {
  Serial.printf("TENNIS_NEAR_HTTP %d\n", poll.status);
  if (poll.error == nullptr && poll.status == HTTP_CODE_OK) {
    if (isRecoveryReply(poll)) {
      nearbySnapshot = {};
      nearbyState = tennis_nearby::State::Loading;
      applySnapshot(poll);
      return;
    }
    tennis_nearby::Snapshot candidate = {};
    if (tennis_nearby::parsePayload(poll.body, poll.length, &candidate) &&
        strcmp(candidate.window.date, nearbyWindow.date) == 0 &&
        candidate.window.startHour == nearbyWindow.startHour &&
        candidate.window.endHour == nearbyWindow.endHour) {
      const uint32_t hash = hashResponse(poll.body, poll.length);
      const bool changed = nearbyState != tennis_nearby::State::Ready || qrPixels != nullptr ||
          nearbyHash != hash || nearbyLength != poll.length;
      clearQr(false);
      nearbySnapshot = candidate;
      nearbyState = tennis_nearby::State::Ready;
      nearbyHash = hash;
      nearbyLength = poll.length;
      if (changed) {
        redraw();
      }
      return;
    }
  }
  nearbySnapshot = {};
  nearbyState = tennis_nearby::State::Error;
  redraw();
}

#ifdef TENNIS_WITH_VOICE
static void voiceFailed(const char *label, const char *detail) {
  voiceErrorLabel = label;
  voiceErrorDetail = detail;
  voicePage = VoicePage::Error;
  Serial.printf("TENNIS_VOICE ERROR %s%s%s\n", label, detail ? " " : "", detail ? detail : "");
  redraw();
}

static bool asciiDigit(uint8_t value) {
  return value >= '0' && value <= '9';
}

static void applyVoiceResult(const SnapshotPoll &poll, bool current) {
  tennis_voice::clearCapture();
  if (!current || poll.error != nullptr || poll.status != HTTP_CODE_OK) {
    Serial.printf("TENNIS_VOICE HTTP %d\n", poll.status);
    voiceFailed(current && poll.status == HTTP_CODE_GATEWAY_TIMEOUT ? "SERVER TIMEOUT" : "VOICE OFFLINE", nullptr);
    return;
  }
  constexpr char prefix[] = "TENNIS_VOICE1\n";
  const size_t prefixSize = sizeof(prefix) - 1;
  if (poll.length < prefixSize || memcmp(poll.body, prefix, prefixSize) != 0) {
    voiceFailed("SAY AGAIN", nullptr);
    return;
  }
  const uint8_t *line = poll.body + prefixSize;
  const size_t length = poll.length - prefixSize;
  constexpr char greenPrefix[] = "GREEN,";
  constexpr char nearbyPrefix[] = "NEAR,";
  constexpr size_t windowSize = sizeof("YYYY-MM-DD,HH,HH\n") - 1;
  const bool green = length == sizeof(greenPrefix) - 1 + windowSize &&
                     memcmp(line, greenPrefix, sizeof(greenPrefix) - 1) == 0;
  const bool nearby = length == sizeof(nearbyPrefix) - 1 + windowSize &&
                      memcmp(line, nearbyPrefix, sizeof(nearbyPrefix) - 1) == 0;
  if (green || nearby) {
    const uint8_t *window = line + (nearby ? sizeof(nearbyPrefix) - 1 : sizeof(greenPrefix) - 1);
    if (window[10] != ',' || window[13] != ',' || window[16] != '\n' || !asciiDigit(window[11]) ||
        !asciiDigit(window[12]) || !asciiDigit(window[14]) || !asciiDigit(window[15])) {
      voiceFailed("SAY AGAIN", "AM/PM + HOURS");
      return;
    }
    const TimeRange range = {
        static_cast<uint8_t>((window[11] - '0') * 10 + window[12] - '0'),
        static_cast<uint8_t>((window[14] - '0') * 10 + window[15] - '0')};
    char date[11] = {};
    memcpy(date, window, sizeof(date) - 1);
    const char *weekday = tennis_calendar::weekdayLabel(date);
    if (weekday == nullptr) {
      voiceFailed("SAY AGAIN", "DATE");
      return;
    }
    if (range.valid()) {
      memcpy(spokenDate, date, sizeof(spokenDate));
      spokenWeekday = weekday;
      spokenRange = range;
      spokenTarget = nearby ? VoiceTarget::Nearby : VoiceTarget::Green;
      voicePage = VoicePage::Confirm;
      Serial.printf("TENNIS_VOICE CHECK %s %s %02u %02u\n", nearby ? "NEAR" : "GREEN",
                    spokenDate, range.start, range.end);
      redraw();
      return;
    }
  }
  if (bodyEquals(line, length, "ERROR,VENUE\n")) {
    voiceFailed("SAY AGAIN", "GREEN");
  } else if (bodyEquals(line, length, "ERROR,DATE\n")) {
    voiceFailed("SAY AGAIN", "DATE");
  } else if (bodyEquals(line, length, "ERROR,TIME\n")) {
    voiceFailed("SAY AGAIN", "AM/PM + HOURS");
  } else if (bodyEquals(line, length, "ERROR,BUSY\n")) {
    voiceFailed("BUSY", nullptr);
  } else if (bodyEquals(line, length, "ERROR,UNAVAILABLE\n")) {
    voiceFailed("VOICE OFFLINE", nullptr);
  } else {
    voiceFailed("SAY AGAIN", nullptr);
  }
}

static void serviceVoice() {
  using tennis_voice::CaptureState;
  static bool armed = false;
  static bool rawPressed = false;
  static bool stablePressed = false;
  static uint32_t changedAt = 0;
  static CaptureState previousState = CaptureState::Idle;
  const uint32_t now = millis();
  const bool pressed = digitalRead(kVoicePin) == LOW;
  if (!armed) {
    armed = !pressed;
    return;
  }
  if (pressed != rawPressed) {
    rawPressed = pressed;
    changedAt = now;
  }
  if (rawPressed != stablePressed && now - changedAt >= kKeyDebounceMs) {
    stablePressed = rawPressed;
    if (stablePressed && configLoaded && rangePage == RangePage::Calendar && qrPixels == nullptr &&
        (voicePage == VoicePage::Idle || voicePage == VoicePage::Error || voicePage == VoicePage::Confirm)) {
      if (WiFi.status() != WL_CONNECTED || snapshotTask == nullptr) {
        voiceFailed("VOICE OFFLINE", nullptr);
      } else if (tennis_voice::startCapture()) {
        voicePage = VoicePage::Record;
        previousState = CaptureState::Idle;
      } else {
        tennis_voice::clearCapture();
        voiceFailed("MIC ERROR", nullptr);
      }
    } else if (!stablePressed && voicePage == VoicePage::Record) {
      tennis_voice::stopCapture();
    }
  }
  if (voicePage != VoicePage::Record) {
    return;
  }
  const CaptureState state = tennis_voice::captureState();
  if (state == CaptureState::Ready && !stablePressed) {
    pendingVoiceUpload = true;
    voicePage = VoicePage::Send;
    Serial.printf("TENNIS_VOICE SEND %u\n", static_cast<unsigned>(tennis_voice::capturedLength()));
    redraw();
  } else if (state == CaptureState::Error) {
    tennis_voice::clearCapture();
    voiceFailed("SAY AGAIN", nullptr);
  } else if (state != previousState) {
    previousState = state;
    if (state == CaptureState::Recording) {
      Serial.println("TENNIS_VOICE REC");
    }
    redraw();
  }
}
#endif

static void serviceNetwork() {
  if (!configLoaded) {
    return;
  }
  const uint32_t now = millis();
  const bool connected = WiFi.status() == WL_CONNECTED;
  if (snapshotReady.exchange(false, std::memory_order_acquire)) {
    snapshotInFlight = false;
    const bool current = connected && snapshotPoll.networkGeneration == networkGeneration;
#ifdef TENNIS_WITH_VOICE
    if (snapshotPoll.audioLength != 0) {
      applyVoiceResult(snapshotPoll, current);
    } else
#endif
    if (current) {
      if (snapshotPoll.nearby) {
        applyNearby(snapshotPoll);
      } else if (snapshotPoll.detailDate[0] != 0) {
        applyDetail(snapshotPoll);
      } else {
        applySnapshot(snapshotPoll);
      }
    }
    memset(snapshotPoll.body, 0, sizeof(snapshotPoll.body));
  }
  if (!connected) {
#ifdef TENNIS_WITH_VOICE
    if (pendingVoiceUpload) {
      pendingVoiceUpload = false;
      tennis_voice::clearCapture();
      voiceFailed("VOICE OFFLINE", nullptr);
    }
#endif
    if (wasConnected) {
      wasConnected = false;
      ++networkGeneration;
      pendingImmediatePoll = false;
      if (rangePage == RangePage::Detail) {
        detailSnapshot = {};
        detailState = tennis_detail::State::Error;
      } else if (rangePage == RangePage::Nearby) {
        nearbySnapshot = {};
        nearbyState = tennis_nearby::State::Error;
      }
      clearQr(false);
      setUiState(UiState::ConnectingWiFi, true);
      if (rangePage == RangePage::Detail || rangePage == RangePage::Nearby) {
        redraw();
      }
    }
    if (!wifiStarted || now - wifiAttemptAt >= kWiFiConnectTimeoutMs) {
      if (wifiStarted) {
        WiFi.disconnect(false, false);
      }
      if (!wifiStarted || now - wifiRetryAt >= kWiFiRetryMs) {
        wifiRetryAt = now;
        beginWiFi();
      }
    }
    return;
  }

  if (!wasConnected) {
    wasConnected = true;
    pendingImmediatePoll = true;
    configTime(8 * 3600, 0, "ntp.aliyun.com", "pool.ntp.org");
  }
  const uint32_t pollInterval = (qrPixels != nullptr || !hasCalendar) ?
      kRecoveryPollIntervalMs : kNormalPollIntervalMs;
  const bool sendingDetail = rangePage == RangePage::Detail;
  const bool sendingNearby = rangePage == RangePage::Nearby;
  TimeRange range = viewRange();
  if (sendingDetail) {
    range = {detailWindow.startHour, detailWindow.endHour};
  } else if (sendingNearby) {
    range = {nearbyWindow.startHour, nearbyWindow.endHour};
  }
  bool shouldPoll = range.valid() && (pendingImmediatePoll || now - lastPollAt >= pollInterval);
#ifdef TENNIS_WITH_VOICE
  const bool sendingVoice = pendingVoiceUpload;
  shouldPoll = sendingVoice || (shouldPoll && voicePage == VoicePage::Idle);
#else
  constexpr bool sendingVoice = false;
#endif
  if (snapshotTask != nullptr && shouldPoll && !snapshotInFlight) {
    if (!sendingVoice) {
      pendingImmediatePoll = false;
      lastPollAt = now;
      if (!hasCalendar && !sendingDetail && !sendingNearby && qrPixels == nullptr) {
        setUiState(UiState::ConnectingServer);
      }
    }
    // These three parsed fields occupy adjacent bytes in packedConfig. The
    // worker receives a private copy so USB provisioning can replace it safely.
    const size_t credentialsSize = config.caCert - config.endpoint + strlen(config.caCert) + 1;
    memcpy(snapshotPoll.credentials, config.endpoint, credentialsSize);
    snapshotPoll.timeoutMs = sendingVoice ? kHttpTimeoutMs : currentHttpTimeoutMs();
    snapshotPoll.networkGeneration = networkGeneration;
    snapshotPoll.range = range;
    snapshotPoll.nearby = sendingNearby;
    if (sendingDetail) {
      memcpy(snapshotPoll.detailDate, detailWindow.date, sizeof(snapshotPoll.detailDate));
    } else if (sendingNearby) {
      memcpy(snapshotPoll.detailDate, nearbyWindow.date, sizeof(snapshotPoll.detailDate));
    } else {
      snapshotPoll.detailDate[0] = 0;
    }
#ifdef TENNIS_WITH_VOICE
    snapshotPoll.audio = sendingVoice ? tennis_voice::capturedPcm() : nullptr;
    snapshotPoll.audioLength = sendingVoice ? tennis_voice::capturedLength() : 0;
    pendingVoiceUpload = false;
#endif
    snapshotPoll.status = 0;
    snapshotPoll.error = nullptr;
    snapshotPoll.oversizedResponse = false;
    snapshotPoll.length = 0;
    snapshotInFlight = true;
    xTaskNotifyGive(snapshotTask);
  }
}

static void printCalendarStatus() {
  if (rangePage == RangePage::Start || rangePage == RangePage::End) {
    Serial.printf("TENNIS_RANGE %s %02u %02u%s\n", rangePage == RangePage::Start ? "START" : "END",
                  draftRange.start, draftRange.end, rangeSaveError ? " SAVE_ERR" : "");
  }
  if (!hasCalendar) {
    Serial.println("TENNIS_CAL_STATUS NO_CAL");
    return;
  }
  char capturedAt[20] = {};
  tennis_calendar::captureForOffset(calendarSnapshot, focusedOffset, capturedAt, sizeof(capturedAt));
  char focusedDate[11] = "-";
  if (focusedOffset >= 0) {
    tennis_calendar::dateForOffset(calendarSnapshot, focusedOffset, focusedDate, sizeof(focusedDate));
  }
  const TimeRange range = viewRange();
  Serial.printf("TENNIS_CAL_STATUS RANGE %02u %02u OFF %d DATE %s CAP %s\n",
                range.start, range.end, focusedOffset, focusedDate, capturedAt);
  static constexpr char kMarks[] = "UFHN";
  for (int offset = 0; offset < tennis_calendar::kCalendarDays; ++offset) {
    const auto &entry = calendarSnapshot.days[offset];
    if (entry.capturedAt[0] == 0) {
      continue;
    }
    Serial.printf("TENNIS_CAL_ENTRY %d %c %s\n", offset, kMarks[static_cast<uint8_t>(entry.mark)],
                  entry.capturedAt);
  }
}

static void printDetailStatus() {
  if (rangePage != RangePage::Detail) {
    Serial.println("TENNIS_DETAIL_STATUS CLOSED");
    return;
  }
  const bool ready = detailState == tennis_detail::State::Ready;
  const char *status = ready ? "READY" : detailState == tennis_detail::State::Error ? "ERROR" : "LOADING";
  Serial.printf("TENNIS_DETAIL_STATUS %s %s %02u %02u CAP %s CARD %d SET %d COUNT %u\n",
                status, detailWindow.date, detailWindow.startHour, detailWindow.endHour,
                ready && detailSnapshot.capturedAt[0] != 0 ? detailSnapshot.capturedAt : "-",
                detailIndex, detailCard == DetailCard::Settings, ready ? detailSnapshot.count : 0);
  if (ready) {
    for (int index = 0; index < detailSnapshot.count; ++index) {
      const auto &court = detailSnapshot.courts[index];
      Serial.printf("TENNIS_DETAIL_COURT OUT%02u", court.court);
      for (const int32_t hour : court.hours) {
        if (hour < 0) {
          Serial.printf(",%c", hour == tennis_detail::kSold ? 'X' :
                        hour == tennis_detail::kAvailable ? 'A' : '-');
        } else {
          Serial.printf(",%ld", static_cast<long>(hour));
        }
      }
      Serial.println();
    }
  }
}

static void printNearbyStatus() {
  if (rangePage != RangePage::Nearby) {
    Serial.println("TENNIS_NEAR_STATUS CLOSED");
    return;
  }
  const bool ready = nearbyState == tennis_nearby::State::Ready;
  const char *status = ready ? "READY" : nearbyState == tennis_nearby::State::Error ? "ERROR" : "LOADING";
  Serial.printf("TENNIS_NEAR_STATUS %s %s %02u %02u\n", status,
                nearbyWindow.date, nearbyWindow.startHour, nearbyWindow.endHour);
  if (!ready) {
    return;
  }
  for (size_t index = 0; index < tennis_nearby::kVenueCount; ++index) {
    const auto &venue = nearbySnapshot.venues[index];
    char price[16] = "-";
    if (venue.priceFen >= 0) {
      snprintf(price, sizeof(price), "%ld", static_cast<long>(venue.priceFen));
    }
    Serial.printf("TENNIS_NEAR_VENUE %s,%s,%u,%c,%u,%s,%s\n", tennis_nearby::kVenueCodes[index],
                  venue.name, venue.distanceMeters, venue.state, venue.count, price,
                  venue.capturedAt[0] ? venue.capturedAt : "-");
  }
}

static void tapKey() {
#ifdef TENNIS_WITH_VOICE
  if (voicePage != VoicePage::Idle) {
    if (voicePage == VoicePage::Confirm || voicePage == VoicePage::Error) {
      voicePage = VoicePage::Idle;
      redraw();
    }
    return;
  }
#endif
  if (!configLoaded || qrPixels != nullptr) {
    return;
  }
  if (rangePage == RangePage::Start) {
    draftRange.start = (draftRange.start + 1) % 24;
    if (draftRange.end <= draftRange.start) {
      draftRange.end = draftRange.start + 1;
    }
  } else if (rangePage == RangePage::End) {
    draftRange.end = draftRange.end < 24 ? draftRange.end + 1 : draftRange.start + 1;
    rangeSaveError = false;
  } else if (rangePage == RangePage::Detail) {
    if (detailCard == DetailCard::Settings) {
      detailCard = DetailCard::Court;
      detailIndex = 0;
    } else if (detailCard == DetailCard::Nearby) {
      detailCard = DetailCard::Settings;
    } else if (detailIndex + 1 < detailSnapshot.count) {
      ++detailIndex;
    } else {
      detailCard = DetailCard::Nearby;
    }
  } else if (rangePage == RangePage::Nearby) {
    pendingImmediatePoll = true;
    if (nearbyState != tennis_nearby::State::Ready) {
      nearbyState = tennis_nearby::State::Loading;
    }
  } else if (hasCalendar) {
    const int nextOffset = tennis_calendar::nextFocus(calendarSnapshot, focusedOffset);
    if (nextOffset == focusedOffset) {
      return;
    }
    focusedOffset = nextOffset;
  } else {
    return;
  }
  redraw();
}

static void openNearbyPage(const char *date, TimeRange range) {
  memcpy(nearbyWindow.date, date, sizeof(nearbyWindow.date));
  nearbyWindow.startHour = range.start;
  nearbyWindow.endHour = range.end;
  nearbySnapshot = {};
  nearbyState = tennis_nearby::State::Loading;
  rangePage = RangePage::Nearby;
  ++networkGeneration;
  pendingImmediatePoll = true;
}

static void leaveDatedPage(const char *date, RangePage next) {
  ++networkGeneration;
  pendingImmediatePoll = true;
  memcpy(previousRangeDate, date, sizeof(previousRangeDate));
  clearCalendarData();
  uiState = WiFi.status() == WL_CONNECTED ? UiState::ConnectingServer : UiState::ConnectingWiFi;
  rangePage = next;
}

static void holdKey() {
#ifdef TENNIS_WITH_VOICE
  if (voicePage != VoicePage::Idle) {
    if (voicePage == VoicePage::Confirm) {
      temporaryRange = spokenRange;
      voicePage = VoicePage::Idle;
      if (spokenTarget == VoiceTarget::Nearby) {
        openNearbyPage(spokenDate, spokenRange);
        Serial.printf("TENNIS_VOICE CONFIRMED NEAR %s %02u %02u\n",
                      spokenDate, spokenRange.start, spokenRange.end);
      } else {
        leaveDatedPage(spokenDate, RangePage::Calendar);
        Serial.printf("TENNIS_VOICE CONFIRMED %s %02u %02u\n",
                      spokenDate, spokenRange.start, spokenRange.end);
      }
      redraw();
    }
    return;
  }
#endif
  if (!configLoaded || qrPixels != nullptr) {
    return;
  }
  if (rangePage == RangePage::Calendar) {
    if (hasCalendar && tennis_calendar::dateForOffset(calendarSnapshot, focusedOffset, detailWindow.date,
                                                     sizeof(detailWindow.date))) {
      const TimeRange range = viewRange();
      detailWindow.startHour = range.start;
      detailWindow.endHour = range.end;
      detailSnapshot = {};
      detailState = tennis_detail::State::Loading;
      detailIndex = 0;
      detailCard = DetailCard::Court;
      rangePage = RangePage::Detail;
      ++networkGeneration;
      pendingImmediatePoll = true;
    } else {
      draftRange = monitoredRange;
      rangePage = RangePage::Start;
    }
  } else if (rangePage == RangePage::Detail) {
    if (detailCard == DetailCard::Nearby) {
      openNearbyPage(detailWindow.date, {detailWindow.startHour, detailWindow.endHour});
    } else if (detailCard == DetailCard::Settings) {
      draftRange = monitoredRange;
      leaveDatedPage(detailWindow.date, RangePage::Start);
    } else {
      leaveDatedPage(detailWindow.date, RangePage::Calendar);
    }
  } else if (rangePage == RangePage::Nearby) {
    leaveDatedPage(nearbyWindow.date, RangePage::Calendar);
  } else if (rangePage == RangePage::Start) {
    rangePage = RangePage::End;
  } else {
    const bool changed = draftRange.start != monitoredRange.start || draftRange.end != monitoredRange.end;
    if (changed) {
      const uint16_t packedRange = (static_cast<uint16_t>(draftRange.start) << 8) | draftRange.end;
      if (!draftRange.valid() || preferences.putUShort(kRangeKey, packedRange) != sizeof(packedRange) ||
          preferences.getUShort(kRangeKey) != packedRange) {
        rangeSaveError = true;
        redraw();
        return;
      }
    }
    if (changed
#ifdef TENNIS_WITH_VOICE
        || temporaryRange.valid()
#endif
    ) {
      if (hasCalendar && focusedOffset >= 0) {
        tennis_calendar::dateForOffset(calendarSnapshot, focusedOffset, previousRangeDate,
                                       sizeof(previousRangeDate));
      }
      monitoredRange = draftRange;
#ifdef TENNIS_WITH_VOICE
      temporaryRange = {};
#endif
      ++networkGeneration;
      pendingImmediatePoll = true;
      clearCalendarData();
      uiState = WiFi.status() == WL_CONNECTED ? UiState::ConnectingServer : UiState::ConnectingWiFi;
    }
    rangePage = RangePage::Calendar;
  }
  rangeSaveError = false;
  redraw();
}

static void serviceKey() {
  static bool rawPressed = false;
  static bool stablePressed = false;
  static bool longHandled = false;
  static uint32_t changedAt = 0;
  static uint32_t pressedAt = 0;

  const uint32_t now = millis();
  const bool isPressed = digitalRead(kKeyPin) == LOW;
  if (isPressed != rawPressed) {
    rawPressed = isPressed;
    changedAt = now;
  }
  if (rawPressed != stablePressed && now - changedAt >= kKeyDebounceMs) {
    stablePressed = rawPressed;
    if (stablePressed) {
      pressedAt = changedAt;
      longHandled = false;
    } else if (!longHandled) {
      if (changedAt - pressedAt >= kKeyHoldMs) {
        holdKey();
      } else {
        tapKey();
      }
    }
  }
  if (stablePressed && rawPressed && !longHandled && now - pressedAt >= kKeyHoldMs) {
    longHandled = true;
    holdKey();
  }
}

static void handleConfigFrame() {
  if (saveConfigFrame()) {
    ++networkGeneration;
    memset(configFrame, 0, sizeof(configFrame));
    WiFi.disconnect(false, false);
    wifiStarted = false;
    wasConnected = false;
    pendingImmediatePoll = false;
    Serial.println("TENNIS_ACK CONFIG");
    beginWiFi();
  } else {
    memset(configFrame, 0, sizeof(configFrame));
    printError("CONFIG_PAYLOAD");
  }
}

static void handleLine() {
  commandBuffer[commandLength] = 0;
  const char *line = commandBuffer;
  commandLength = 0;

  if (strcmp(line, "TENNIS_INFO") == 0) {
    if (!configLoaded) {
      Serial.println("TENNIS_INFO NO_CONFIG");
    } else if (WiFi.status() != WL_CONNECTED) {
      Serial.println("TENNIS_INFO WIFI_CONNECTING");
    } else if (qrPixels != nullptr) {
      Serial.println("TENNIS_INFO QR");
    } else if (hasCalendar) {
      Serial.println("TENNIS_INFO DATA_OK");
    } else if (uiState == UiState::WaitLogin) {
      Serial.println("TENNIS_INFO WAIT_LOGIN");
    } else if (uiState == UiState::WaitStock) {
      Serial.println("TENNIS_INFO WAIT_STOCK");
    } else if (uiState == UiState::Unavailable) {
      Serial.println("TENNIS_INFO UNAVAILABLE");
    } else {
      Serial.println("TENNIS_INFO NO_DATA");
    }
    return;
  }
  if (strcmp(line, "TENNIS_CAL_STATUS") == 0) {
    printCalendarStatus();
    return;
  }
  if (strcmp(line, "TENNIS_DETAIL_STATUS") == 0) {
    printDetailStatus();
    return;
  }
  if (strcmp(line, "TENNIS_NEAR_STATUS") == 0) {
    printNearbyStatus();
    return;
  }
  constexpr char kConfigPrefix[] = "TENNIS_CONFIG ";
  if (strncmp(line, kConfigPrefix, sizeof(kConfigPrefix) - 1) == 0) {
    const char *end = nullptr;
    size_t length = 0;
    if (!parseUnsigned(line + sizeof(kConfigPrefix) - 1, &end, &length) || *end != 0 ||
        length == 0 || length > kMaxConfigBytes) {
      printError("CONFIG_HEADER");
      return;
    }
    configExpectedBytes = length;
    configReceivedBytes = 0;
    frameStartedAt = millis();
    rxMode = RxMode::ConfigFrame;
    return;
  }
  printError("COMMAND");
}

static void consumeSerial() {
  while (Serial.available() > 0) {
    const int read = Serial.read();
    if (read < 0) {
      return;
    }
    const uint8_t byte = static_cast<uint8_t>(read);
    if (rxMode == RxMode::ConfigFrame) {
      configFrame[configReceivedBytes++] = byte;
      if (configReceivedBytes == configExpectedBytes) {
        rxMode = RxMode::Line;
        handleConfigFrame();
      }
      continue;
    }
    if (rxMode == RxMode::DiscardLine) {
      if (byte == '\n') {
        rxMode = RxMode::Line;
      }
      continue;
    }
    if (byte == '\n') {
      handleLine();
      continue;
    }
    if (commandLength == kMaxCommandBytes) {
      commandLength = 0;
      rxMode = RxMode::DiscardLine;
      printError("LINE_TOO_LONG");
      continue;
    }
    commandBuffer[commandLength++] = static_cast<char>(byte);
  }
}

static void expireSerialFrame() {
  if (rxMode == RxMode::ConfigFrame && millis() - frameStartedAt >= kSerialFrameTimeoutMs) {
    memset(configFrame, 0, sizeof(configFrame));
    configExpectedBytes = 0;
    configReceivedBytes = 0;
    rxMode = RxMode::Line;
    printError("CONFIG_TIMEOUT");
  }
}

static void expireQr() {
  if (qrPixels == nullptr || static_cast<int32_t>(millis() - qrExpiresAt) < 0) {
    return;
  }
  const bool stateChanged = uiState != UiState::WaitLogin;
  clearQr(false);
  setUiState(UiState::WaitLogin, true);
  if (!stateChanged) {
    redraw();
  }
}

}  // namespace

void setup() {
  Serial.setRxBufferSize(kMaxConfigBytes + kMaxCommandBytes + 64);
  Serial.begin(115200);
  pinMode(kKeyPin, INPUT_PULLUP);
#ifdef TENNIS_WITH_VOICE
  pinMode(kVoicePin, INPUT_PULLUP);
#endif
  if (xTaskCreate(fetchSnapshots, "snapshot", 10 * 1024, nullptr, 1, &snapshotTask) != pdPASS) {
    printError("HTTPS_TASK");
  }
  rlcd.RLCD_Init();
  Lvgl_PortInit(kScreenWidth, kScreenHeight, flushDisplay);
  tennis_calendar::initializeIcons();
  if (Lvgl_lock(-1)) {
    page = lv_screen_active();
    redrawLocked();
    Lvgl_unlock();
  }

  preferences.begin(kPreferencesNamespace, false);
  loadSavedRange();
  if (loadSavedConfig()) {
    beginWiFi();
  }
  Serial.println("TENNIS_READY DIRECT");
}

void loop() {
  expireSerialFrame();
  expireQr();
  consumeSerial();
  serviceKey();
#ifdef TENNIS_WITH_VOICE
  serviceVoice();
#endif
  expireSerialFrame();
  expireQr();
  serviceNetwork();
  expireQr();
  delay(2);
}
