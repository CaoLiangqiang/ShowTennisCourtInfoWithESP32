#include <Arduino.h>
#include <HTTPClient.h>
#include <Preferences.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>

#include "display_bsp.h"
#include "src/app_bsp/lvgl_bsp.h"

extern "C" {
LV_FONT_DECLARE(rlcd_chinese_20)
}

namespace {

constexpr int kScreenWidth = 400;
constexpr int kScreenHeight = 300;
constexpr size_t kMaxConfigBytes = 3000;
constexpr size_t kMaxResponseBytes = 900;
constexpr size_t kMaxCommandBytes = 48;
constexpr uint32_t kSerialFrameTimeoutMs = 5000;
constexpr uint32_t kWiFiConnectTimeoutMs = 15000;
constexpr uint32_t kWiFiRetryMs = 5000;
constexpr uint32_t kPollIntervalMs = 30000;
constexpr uint32_t kHttpTimeoutMs = 8000;
constexpr uint32_t kBodyIdleTimeoutMs = 750;
constexpr char kPreferencesNamespace[] = "tennis";
constexpr char kPreferencesKey[] = "packed";

static DisplayPort rlcd(12, 11, 5, 40, 41, kScreenWidth, kScreenHeight);
static Preferences preferences;
static lv_obj_t *page = nullptr;

enum class UiState { WaitingConfig, ConnectingWiFi, ConnectingServer, NoData, Data };
enum class RxMode { Line, DiscardLine, ConfigFrame };

struct Config {
  char *ssid = nullptr;
  char *password = nullptr;
  char *endpoint = nullptr;
  char *bearerToken = nullptr;
  char *caCert = nullptr;
};

static UiState uiState = UiState::WaitingConfig;
static bool hasData = false;
static bool configLoaded = false;
static bool wifiStarted = false;
static bool wasConnected = false;
static bool pendingImmediatePoll = false;
static uint32_t wifiAttemptAt = 0;
static uint32_t wifiRetryAt = 0;
static uint32_t lastPollAt = 0;

static Config config;
static char packedConfig[kMaxConfigBytes + 1] = {};
static char configValidation[kMaxConfigBytes + 1] = {};
static char responseText[kMaxResponseBytes + 1] = {};
static char *responseFields[6] = {};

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

static void drawDataPage() {
  preparePage();
  drawBar(0, 38);
  addLabel("网球余场", 16, 8, 160, LV_TEXT_ALIGN_LEFT, true);
  addLabel("Wi-Fi 直连", 220, 8, 164, LV_TEXT_ALIGN_RIGHT, true);

  addLabel(responseFields[0], 16, 53, 248);
  addLabel(responseFields[5], 272, 53, 112, LV_TEXT_ALIGN_RIGHT);
  drawBar(86, 1);

  addLabel(responseFields[1], 16, 101, 368);
  addLabel(responseFields[2], 16, 137, 180);
  addLabel(responseFields[3], 204, 137, 180, LV_TEXT_ALIGN_RIGHT);
  drawBar(174, 1);

  addLabel(responseFields[4], 16, 190, 368);
  addLabel("Wi-Fi 直连 HTTPS 快照", 16, 232, 368);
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
}

static void redrawLocked() {
  lv_obj_clean(page);
  if (hasData) {
    drawDataPage();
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

static void clearData() {
  memset(responseText, 0, sizeof(responseText));
  memset(responseFields, 0, sizeof(responseFields));
  hasData = false;
}

static void setUiState(UiState state, bool eraseData = false) {
  const bool needsRedraw = uiState != state || (eraseData && hasData);
  uiState = state;
  if (eraseData) {
    clearData();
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

static bool installResponse(const uint8_t *body, size_t length) {
  if (length == 0 || length > kMaxResponseBytes || !validUtf8(body, length, true)) {
    return false;
  }
  size_t effectiveLength = length;
  if (body[effectiveLength - 1] == '\n') {
    --effectiveLength;
  }
  if (effectiveLength == 0 || body[effectiveLength - 1] == '\n') {
    return false;
  }
  memcpy(responseText, body, effectiveLength);
  responseText[effectiveLength] = 0;
  char *field = responseText;
  for (int i = 0; i < 5; ++i) {
    responseFields[i] = field;
    char *newline = strchr(field, '\n');
    if (newline == nullptr || newline == field) {
      clearData();
      return false;
    }
    *newline = 0;
    field = newline + 1;
  }
  if (*field == 0 || strchr(field, '\n') != nullptr) {
    clearData();
    return false;
  }
  responseFields[5] = field;
  hasData = true;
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

static void pollEndpoint() {
  setUiState(UiState::ConnectingServer, true);
  WiFiClientSecure client;
  client.setCACert(config.caCert);
  client.setTimeout(kHttpTimeoutMs);

  HTTPClient http;
  http.useHTTP10(true);
  http.setConnectTimeout(kHttpTimeoutMs);
  http.setTimeout(kHttpTimeoutMs);
  if (!http.begin(client, config.endpoint)) {
    printError("HTTPS_BEGIN");
    setUiState(UiState::NoData, true);
    return;
  }
  http.addHeader("Authorization", String("Bearer ") + config.bearerToken);
  const int status = http.GET();
  if (status <= 0) {
    printError("HTTPS_REQUEST");
    http.end();
    setUiState(UiState::NoData, true);
    return;
  }
  Serial.print("TENNIS_HTTP ");
  Serial.println(status);
  if (status != HTTP_CODE_OK) {
    http.end();
    setUiState(UiState::NoData, true);
    return;
  }

  const int contentLength = http.getSize();
  if (contentLength > static_cast<int>(kMaxResponseBytes)) {
    printError("HTTP_BODY_SIZE");
    http.end();
    setUiState(UiState::NoData, true);
    return;
  }

  WiFiClient *stream = http.getStreamPtr();
  uint8_t body[kMaxResponseBytes] = {};
  size_t received = 0;
  uint32_t lastByteAt = millis();
  bool tooLarge = false;
  bool complete = false;
  while (!tooLarge && !complete) {
    while (stream->available() > 0) {
      if (received == kMaxResponseBytes) {
        tooLarge = true;
        break;
      }
      const int byte = stream->read();
      if (byte < 0) {
        break;
      }
      body[received++] = static_cast<uint8_t>(byte);
      lastByteAt = millis();
    }
    if (contentLength >= 0 && received == static_cast<size_t>(contentLength)) {
      complete = true;
      break;
    }
    if (millis() - lastByteAt >= kBodyIdleTimeoutMs) {
      complete = contentLength < 0;
      break;
    }
    delay(2);
  }
  http.end();

  if (tooLarge || !complete) {
    printError(tooLarge ? "HTTP_BODY_SIZE" : "HTTP_BODY_TIMEOUT");
    setUiState(UiState::NoData, true);
    return;
  }
  if (!installResponse(body, received)) {
    printError("HTTP_BODY_FORMAT");
    setUiState(UiState::NoData, true);
    return;
  }
  uiState = UiState::Data;
  redraw();
}

static void serviceNetwork() {
  if (!configLoaded) {
    return;
  }
  const uint32_t now = millis();
  if (WiFi.status() != WL_CONNECTED) {
    if (wasConnected) {
      wasConnected = false;
      pendingImmediatePoll = false;
      setUiState(UiState::ConnectingWiFi, true);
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
  if (pendingImmediatePoll || now - lastPollAt >= kPollIntervalMs) {
    pendingImmediatePoll = false;
    lastPollAt = now;
    pollEndpoint();
  }
}

static void handleConfigFrame() {
  if (saveConfigFrame()) {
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
    } else if (hasData) {
      Serial.println("TENNIS_INFO DATA_OK");
    } else {
      Serial.println("TENNIS_INFO NO_DATA");
    }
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

}  // namespace

void setup() {
  Serial.setRxBufferSize(kMaxConfigBytes + kMaxCommandBytes + 64);
  Serial.begin(115200);
  rlcd.RLCD_Init();
  Lvgl_PortInit(kScreenWidth, kScreenHeight, flushDisplay);
  if (Lvgl_lock(-1)) {
    page = lv_screen_active();
    redrawLocked();
    Lvgl_unlock();
  }

  preferences.begin(kPreferencesNamespace, false);
  if (loadSavedConfig()) {
    beginWiFi();
  }
  Serial.println("TENNIS_READY DIRECT");
}

void loop() {
  expireSerialFrame();
  consumeSerial();
  expireSerialFrame();
  serviceNetwork();
  delay(2);
}
