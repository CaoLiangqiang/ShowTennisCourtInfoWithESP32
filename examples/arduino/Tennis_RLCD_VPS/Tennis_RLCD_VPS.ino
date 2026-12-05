#include <Arduino.h>
#include <esp_heap_caps.h>

#include "display_bsp.h"
#include "src/app_bsp/lvgl_bsp.h"

extern "C" {
LV_FONT_DECLARE(rlcd_chinese_20)
}

namespace {

constexpr int kScreenWidth = 400;
constexpr int kScreenHeight = 300;
constexpr int kQrArea = 240;
constexpr int kQuietModules = 4;
constexpr uint32_t kFrameTimeoutMs = 3000;
constexpr size_t kMaxLineBytes = 72;
constexpr size_t kMaxDataBytes = 900;
constexpr int kMinQrModules = 21;
constexpr int kMaxQrModules = 69;
constexpr size_t kMaxQrFrameBytes = kMaxQrModules * ((kMaxQrModules + 7) / 8);

static DisplayPort rlcd(12, 11, 5, 40, 41, kScreenWidth, kScreenHeight);
static lv_obj_t *page = nullptr;
static lv_image_dsc_t qrImage = {};

static uint8_t qrRows[kMaxQrFrameBytes] = {};
static uint16_t *qrPixels = nullptr;
static int qrModules = 0;
static int qrSize = 0;
static uint32_t qrExpiresAt = 0;

static char bridgeStatus[16] = "WAIT_LOGIN";
static char dataText[kMaxDataBytes + 1] = {};
static char *dataFields[6] = {};
static bool hasData = false;

enum class RxMode { Line, DiscardLine, QrFrame, DataFrame };
static RxMode rxMode = RxMode::Line;
static char lineBuffer[kMaxLineBytes + 1] = {};
static size_t lineLength = 0;
static uint8_t qrFrame[kMaxQrFrameBytes] = {};
static size_t qrExpectedBytes = 0;
static size_t qrReceivedBytes = 0;
static int pendingQrModules = 0;
static uint32_t pendingQrTtlMs = 0;
static uint8_t dataFrame[kMaxDataBytes + 1] = {};
static size_t dataExpectedBytes = 0;
static size_t dataReceivedBytes = 0;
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
  addLabel("服务器数据", 220, 8, 164, LV_TEXT_ALIGN_RIGHT, true);

  addLabel(dataFields[0], 16, 53, 248);
  addLabel(dataFields[5], 272, 53, 112, LV_TEXT_ALIGN_RIGHT);
  drawBar(86, 1);

  addLabel(dataFields[1], 16, 101, 368);
  addLabel(dataFields[2], 16, 137, 180);
  addLabel(dataFields[3], 204, 137, 180, LV_TEXT_ALIGN_RIGHT);
  drawBar(174, 1);

  addLabel(dataFields[4], 16, 190, 368);
  addLabel("数据由 Mac 串口中转", 16, 232, 368);
}

static const char *waitingMessage() {
  if (strcmp(bridgeStatus, "WAIT_LOGIN") == 0) {
    return "等待手机微信扫码";
  }
  if (strcmp(bridgeStatus, "RECOVERED") == 0) {
    return "微信已登录，等待采集";
  }
  if (strcmp(bridgeStatus, "NO_DATA") == 0) {
    return "本轮未取得余场";
  }
  return "等待 Mac 串口数据";
}

static void drawWaitingPage() {
  preparePage();
  drawBar(0, 38);
  addLabel("网球余场", 16, 8, 190, LV_TEXT_ALIGN_LEFT, true);
  addLabel("等待数据", 244, 8, 140, LV_TEXT_ALIGN_RIGHT, true);
  addLabel(waitingMessage(), 16, 86, 368);
  addLabel("通过 Mac 连接 Tennis 服务器", 16, 232, 368);
}

static void drawQrPage() {
  preparePage();
  drawBar(0, 32);
  addLabel("扫码登录", 16, 6, 180, LV_TEXT_ALIGN_LEFT, true);
  addLabel("手机微信确认", 226, 6, 158, LV_TEXT_ALIGN_RIGHT, true);

  lv_obj_t *image = lv_image_create(page);
  lv_image_set_src(image, &qrImage);
  lv_obj_set_pos(image, (kScreenWidth - qrSize) / 2, 35 + (kQrArea - qrSize) / 2);
  addLabel("Mac 串口桥接", 16, 278, 368, LV_TEXT_ALIGN_CENTER);
}

static void redrawLocked() {
  lv_obj_clean(page);
  if (qrPixels != nullptr) {
    drawQrPage();
  } else if (hasData) {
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

static void clearQrLocked() {
  if (qrPixels != nullptr) {
    lv_obj_clean(page);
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

static void clearData() {
  memset(dataText, 0, sizeof(dataText));
  memset(dataFields, 0, sizeof(dataFields));
  hasData = false;
}

static void printError(const char *code) {
  Serial.print("TENNIS_ERROR ");
  Serial.println(code);
}

static bool parseUnsigned(const char *text, const char **end, uint32_t *value) {
  if (*text < '0' || *text > '9') {
    return false;
  }
  uint32_t result = 0;
  while (*text >= '0' && *text <= '9') {
    const uint32_t digit = static_cast<uint32_t>(*text - '0');
    if (result > (UINT32_MAX - digit) / 10) {
      return false;
    }
    result = result * 10 + digit;
    ++text;
  }
  *end = text;
  *value = result;
  return true;
}

static bool validQrModules(uint32_t modules) {
  return modules >= kMinQrModules && modules <= kMaxQrModules &&
         (modules - kMinQrModules) % 4 == 0;
}

static bool validUtf8(const uint8_t *bytes, size_t length) {
  for (size_t i = 0; i < length;) {
    const uint8_t c = bytes[i];
    if (c <= 0x7f) {
      if (c != '\n' && (c < 0x20 || c > 0x7e)) {
        return false;
      }
      ++i;
      continue;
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

static bool installDataFrame() {
  if (!validUtf8(dataFrame, dataExpectedBytes)) {
    return false;
  }
  size_t newlineCount = 0;
  for (size_t i = 0; i < dataExpectedBytes; ++i) {
    if (dataFrame[i] == '\n') {
      ++newlineCount;
    }
  }
  if (newlineCount != 5 && !(newlineCount == 6 && dataFrame[dataExpectedBytes - 1] == '\n')) {
    return false;
  }

  dataFrame[dataExpectedBytes] = 0;
  memcpy(dataText, dataFrame, dataExpectedBytes + 1);

  char *field = dataText;
  for (int i = 0; i < 5; ++i) {
    dataFields[i] = field;
    char *newline = strchr(field, '\n');
    if (newline == nullptr) {
      return false;
    }
    *newline = 0;
    field = newline + 1;
  }
  dataFields[5] = field;
  char *trailing = strchr(field, '\n');
  if (trailing != nullptr) {
    if (trailing[1] != 0) {
      return false;
    }
    *trailing = 0;
  }
  hasData = true;
  memset(dataFrame, 0, sizeof(dataFrame));
  return true;
}

static bool qrPaddingIsClear() {
  const size_t rowBytes = (pendingQrModules + 7) / 8;
  const int remainder = pendingQrModules % 8;
  if (remainder == 0) {
    return true;
  }
  const uint8_t unusedMask = static_cast<uint8_t>((1u << (8 - remainder)) - 1u);
  for (int row = 0; row < pendingQrModules; ++row) {
    if ((qrFrame[row * rowBytes + rowBytes - 1] & unusedMask) != 0) {
      return false;
    }
  }
  return true;
}

static bool installQrFrame() {
  if (!qrPaddingIsClear()) {
    return false;
  }
  const int modulePixels = kQrArea / (pendingQrModules + 2 * kQuietModules);
  const int size = (pendingQrModules + 2 * kQuietModules) * modulePixels;
  const size_t pixelCount = static_cast<size_t>(size) * size;
  auto *newPixels = static_cast<uint16_t *>(
      heap_caps_malloc(pixelCount * sizeof(uint16_t), MALLOC_CAP_SPIRAM));
  if (newPixels == nullptr) {
    return false;
  }
  memset(newPixels, 0xff, pixelCount * sizeof(uint16_t));

  const size_t rowBytes = (pendingQrModules + 7) / 8;
  for (int row = 0; row < pendingQrModules; ++row) {
    for (int col = 0; col < pendingQrModules; ++col) {
      if ((qrFrame[row * rowBytes + col / 8] & (0x80 >> (col % 8))) == 0) {
        continue;
      }
      const int x = (col + kQuietModules) * modulePixels;
      const int y = (row + kQuietModules) * modulePixels;
      for (int dy = 0; dy < modulePixels; ++dy) {
        memset(newPixels + (y + dy) * size + x, 0, modulePixels * sizeof(uint16_t));
      }
    }
  }

  if (!Lvgl_lock(-1)) {
    heap_caps_free(newPixels);
    return false;
  }
  clearQrLocked();
  memcpy(qrRows, qrFrame, qrExpectedBytes);
  qrModules = pendingQrModules;
  qrSize = size;
  qrPixels = newPixels;
  qrExpiresAt = millis() + pendingQrTtlMs;
  qrImage.header.magic = LV_IMAGE_HEADER_MAGIC;
  qrImage.header.cf = LV_COLOR_FORMAT_RGB565;
  qrImage.header.w = qrSize;
  qrImage.header.h = qrSize;
  qrImage.header.stride = qrSize * sizeof(uint16_t);
  qrImage.data_size = pixelCount * sizeof(uint16_t);
  qrImage.data = reinterpret_cast<const uint8_t *>(qrPixels);
  redrawLocked();
  Lvgl_unlock();
  memset(qrFrame, 0, sizeof(qrFrame));
  return true;
}

static bool isKnownStatus(const char *value) {
  return strcmp(value, "QUIET") == 0 || strcmp(value, "WAIT_LOGIN") == 0 ||
         strcmp(value, "RECOVERED") == 0 || strcmp(value, "NO_DATA") == 0;
}

static void beginQrFrame(uint32_t modules, uint32_t ttlMs) {
  if (!validQrModules(modules) || ttlMs < 1000 || ttlMs > 60000) {
    printError("QR_HEADER");
    return;
  }
  pendingQrModules = static_cast<int>(modules);
  pendingQrTtlMs = ttlMs;
  qrExpectedBytes = modules * ((modules + 7) / 8);
  qrReceivedBytes = 0;
  frameStartedAt = millis();
  rxMode = RxMode::QrFrame;
}

static void beginDataFrame(uint32_t length) {
  if (length < 5 || length > kMaxDataBytes) {
    printError("DATA_HEADER");
    return;
  }
  dataExpectedBytes = length;
  dataReceivedBytes = 0;
  frameStartedAt = millis();
  rxMode = RxMode::DataFrame;
}

static void handleLine() {
  lineBuffer[lineLength] = 0;
  const char *line = lineBuffer;
  lineLength = 0;

  if (strcmp(line, "TENNIS_CLEAR") == 0) {
    clearData();
    strcpy(bridgeStatus, "WAIT_LOGIN");
    if (Lvgl_lock(-1)) {
      clearQrLocked();
      redrawLocked();
      Lvgl_unlock();
    }
    Serial.println("TENNIS_ACK CLEAR");
    return;
  }
  constexpr char kStatusPrefix[] = "TENNIS_STATUS ";
  if (strncmp(line, kStatusPrefix, sizeof(kStatusPrefix) - 1) == 0) {
    const char *status = line + sizeof(kStatusPrefix) - 1;
    if (!isKnownStatus(status)) {
      printError("STATUS");
      return;
    }
    strcpy(bridgeStatus, status);
    redraw();
    Serial.println("TENNIS_ACK STATUS");
    return;
  }
  constexpr char kQrPrefix[] = "TENNIS_QR ";
  if (strncmp(line, kQrPrefix, sizeof(kQrPrefix) - 1) == 0) {
    const char *cursor = line + sizeof(kQrPrefix) - 1;
    const char *end = nullptr;
    uint32_t modules = 0;
    uint32_t ttlMs = 0;
    if (!parseUnsigned(cursor, &end, &modules) || *end != ' ' ||
        !parseUnsigned(end + 1, &end, &ttlMs) || *end != 0) {
      printError("QR_HEADER");
      return;
    }
    beginQrFrame(modules, ttlMs);
    return;
  }
  constexpr char kDataPrefix[] = "TENNIS_DATA ";
  if (strncmp(line, kDataPrefix, sizeof(kDataPrefix) - 1) == 0) {
    const char *end = nullptr;
    uint32_t length = 0;
    if (!parseUnsigned(line + sizeof(kDataPrefix) - 1, &end, &length) || *end != 0) {
      printError("DATA_HEADER");
      return;
    }
    beginDataFrame(length);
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
    if (rxMode == RxMode::QrFrame) {
      qrFrame[qrReceivedBytes++] = byte;
      if (qrReceivedBytes == qrExpectedBytes) {
        rxMode = RxMode::Line;
        if (installQrFrame()) {
          Serial.println("TENNIS_ACK QR");
        } else {
          memset(qrFrame, 0, sizeof(qrFrame));
          printError("QR_FRAME");
        }
      }
      continue;
    }
    if (rxMode == RxMode::DataFrame) {
      dataFrame[dataReceivedBytes++] = byte;
      if (dataReceivedBytes == dataExpectedBytes) {
        rxMode = RxMode::Line;
        if (installDataFrame()) {
          redraw();
          Serial.println("TENNIS_ACK DATA");
        } else {
          memset(dataFrame, 0, sizeof(dataFrame));
          printError("DATA_PAYLOAD");
        }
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
    if (lineLength == kMaxLineBytes) {
      lineLength = 0;
      rxMode = RxMode::DiscardLine;
      printError("LINE_TOO_LONG");
      continue;
    }
    lineBuffer[lineLength++] = static_cast<char>(byte);
  }
}

static void expireFramesAndQr() {
  const uint32_t now = millis();
  if ((rxMode == RxMode::QrFrame || rxMode == RxMode::DataFrame) &&
      now - frameStartedAt >= kFrameTimeoutMs) {
    if (rxMode == RxMode::QrFrame) {
      memset(qrFrame, 0, sizeof(qrFrame));
      printError("QR_TIMEOUT");
    } else {
      memset(dataFrame, 0, sizeof(dataFrame));
      printError("DATA_TIMEOUT");
    }
    rxMode = RxMode::Line;
  }
  if (qrPixels != nullptr && static_cast<int32_t>(now - qrExpiresAt) >= 0) {
    if (Lvgl_lock(-1)) {
      clearQrLocked();
      strcpy(bridgeStatus, "WAIT_LOGIN");
      redrawLocked();
      Lvgl_unlock();
    }
  }
}

}  // namespace

void setup() {
  Serial.begin(115200);
  rlcd.RLCD_Init();
  Lvgl_PortInit(kScreenWidth, kScreenHeight, flushDisplay);
  if (Lvgl_lock(-1)) {
    page = lv_screen_active();
    redrawLocked();
    Lvgl_unlock();
  }
}

void loop() {
  expireFramesAndQr();
  consumeSerial();
  expireFramesAndQr();
}
