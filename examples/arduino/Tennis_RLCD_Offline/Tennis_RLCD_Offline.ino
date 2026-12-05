#include <Arduino.h>
#include <algorithm>
#include <esp_heap_caps.h>

#include "display_bsp.h"
#include "src/app_bsp/lvgl_bsp.h"
#include "src/data/TennisReplay.generated.h"
#include "src/data/TennisTestQr.generated.h"

extern "C" {
LV_FONT_DECLARE(rlcd_chinese_20)
}

constexpr int kScreenWidth = 400;
constexpr int kScreenHeight = 300;
constexpr int kKeyPin = 18;
constexpr uint32_t kDebounceMs = 25;
constexpr uint32_t kHoldMs = 1000;

constexpr int kQrArea = 240;
constexpr int kQuietModules = 4;
constexpr int kModulePixels = kQrArea / (tennis_qr::kModules + 2 * kQuietModules);
constexpr int kQrSize = (tennis_qr::kModules + 2 * kQuietModules) * kModulePixels;
static_assert(kModulePixels >= 3, "Test QR must fit at three pixels per module or more");

static DisplayPort rlcd(12, 11, 5, 40, 41, kScreenWidth, kScreenHeight);
static lv_obj_t *replayPage;
static lv_obj_t *qrPage;
static lv_image_dsc_t qrImage;

static void flushDisplay(lv_display_t *display, const lv_area_t *area, uint8_t *colorMap) {
  const auto *pixel = reinterpret_cast<const uint16_t *>(colorMap);
  for (int y = area->y1; y <= area->y2; ++y) {
    for (int x = area->x1; x <= area->x2; ++x) {
      const uint8_t color = *pixel < 0x7fff ? ColorBlack : ColorWhite;
      rlcd.RLCD_SetPixel(x, y, color);
      ++pixel;
    }
  }
  rlcd.RLCD_Display();
  lv_display_flush_ready(display);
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

static void addLabel(lv_obj_t *page, const char *text, int x, int y, int width,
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

static void drawReplayPage() {
  using namespace tennis_replay;
  preparePage(replayPage);
  drawBar(replayPage, 0, 42);
  addLabel(replayPage, "网球余场", 16, 9, 190, LV_TEXT_ALIGN_LEFT, true);
  addLabel(replayPage, "离线回放", 268, 9, 116, LV_TEXT_ALIGN_RIGHT, true);

  addLabel(replayPage, kVenue, 16, 60, 236);
  addLabel(replayPage, kPartial ? "部分覆盖" : "完整覆盖", 260, 60, 124, LV_TEXT_ALIGN_RIGHT);
  drawBar(replayPage, 94, 1);

  char value[64];
  addLabel(replayPage, kDate, 16, 109, 190);
  snprintf(value, sizeof(value), "连续 %d 小时", kDurationMinutes / 60);
  addLabel(replayPage, value, 246, 109, 138, LV_TEXT_ALIGN_RIGHT);

  snprintf(value, sizeof(value), "%s - %s", kStart, kEnd);
  addLabel(replayPage, value, 16, 147, 172);
  snprintf(value, sizeof(value), "%d 元/小时", kHourlyYuan);
  addLabel(replayPage, value, 206, 147, 178, LV_TEXT_ALIGN_RIGHT);

  addLabel(replayPage, kCourt, 16, 181, 175);
  snprintf(value, sizeof(value), "合计 %d 元", kTotalYuan);
  addLabel(replayPage, value, 209, 181, 175, LV_TEXT_ALIGN_RIGHT);
  drawBar(replayPage, 212, 1);

  snprintf(value, sizeof(value), "采集 %s", kCapturedAt);
  addLabel(replayPage, value, 16, 224, 368);
  addLabel(replayPage, "长按 KEY 打开二维码", 16, 264, 368);
}

static void drawQrPage() {
  preparePage(qrPage);
  addLabel(qrPage, "二维码测试", 16, 7, 180);
  addLabel(qrPage, "离线原型", 270, 7, 114, LV_TEXT_ALIGN_RIGHT);

  const size_t pixelCount = kQrSize * kQrSize;
  auto *pixels = static_cast<uint16_t *>(heap_caps_malloc(pixelCount * sizeof(uint16_t), MALLOC_CAP_SPIRAM));
  assert(pixels != nullptr);
  std::fill_n(pixels, pixelCount, uint16_t{0xffff});

  for (int row = 0; row < tennis_qr::kModules; ++row) {
    for (int col = 0; col < tennis_qr::kModules; ++col) {
      if ((tennis_qr::kRows[row][col / 8] & (0x80 >> (col % 8))) == 0) {
        continue;
      }
      const int y = (row + kQuietModules) * kModulePixels;
      const int x = (col + kQuietModules) * kModulePixels;
      for (int dy = 0; dy < kModulePixels; ++dy) {
        std::fill_n(pixels + (y + dy) * kQrSize + x, kModulePixels, uint16_t{0});
      }
    }
  }

  qrImage.header.magic = LV_IMAGE_HEADER_MAGIC;
  qrImage.header.cf = LV_COLOR_FORMAT_RGB565;
  qrImage.header.w = kQrSize;
  qrImage.header.h = kQrSize;
  qrImage.header.stride = kQrSize * sizeof(uint16_t);
  qrImage.data_size = pixelCount * sizeof(uint16_t);
  qrImage.data = reinterpret_cast<const uint8_t *>(pixels);

  lv_obj_t *image = lv_image_create(qrPage);
  lv_image_set_src(image, &qrImage);
  lv_obj_set_pos(image, (kScreenWidth - kQrSize) / 2, 35 + (kQrArea - kQrSize) / 2);
  addLabel(qrPage, "扫码打开微雪文档", 16, 273, 208);
  addLabel(qrPage, "长按 KEY 返回", 224, 273, 160, LV_TEXT_ALIGN_RIGHT);
}

static void switchPage() {
  if (Lvgl_lock(-1)) {
    const bool showQr = lv_screen_active() == replayPage;
    lv_screen_load(showQr ? qrPage : replayPage);
    lv_refr_now(lv_display_get_default());
    Lvgl_unlock();
    Serial.println(showQr ? "TENNIS_VIEW qr-test" : "TENNIS_VIEW replay");
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(kKeyPin, INPUT_PULLUP);
  rlcd.RLCD_Init();
  Lvgl_PortInit(kScreenWidth, kScreenHeight, flushDisplay);

  if (Lvgl_lock(-1)) {
    replayPage = lv_screen_active();
    qrPage = lv_obj_create(nullptr);
    drawReplayPage();
    drawQrPage();
    lv_refr_now(lv_display_get_default());
    Lvgl_unlock();
    Serial.printf("TENNIS_READY replay %s; QR %d modules, %d px/module\n",
                  tennis_replay::kSourceRevision, tennis_qr::kModules, kModulePixels);
  }
}

void loop() {
  static bool rawPressed = false;
  static bool stablePressed = false;
  static bool handled = false;
  static uint32_t changedAt = 0;
  static uint32_t pressedAt = 0;

  const uint32_t now = millis();
  const bool isPressed = digitalRead(kKeyPin) == LOW;
  if (isPressed != rawPressed) {
    rawPressed = isPressed;
    changedAt = now;
  }
  if (rawPressed != stablePressed && now - changedAt >= kDebounceMs) {
    stablePressed = rawPressed;
    if (stablePressed) {
      pressedAt = now;
      handled = false;
    }
  }
  if (stablePressed && rawPressed && !handled && now - pressedAt >= kHoldMs) {
    handled = true;
    switchPage();
  }
  delay(5);
}
