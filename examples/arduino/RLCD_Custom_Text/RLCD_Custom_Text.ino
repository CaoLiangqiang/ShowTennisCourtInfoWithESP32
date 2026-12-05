#include <Arduino.h>

#include "display_bsp.h"
#include "src/app_bsp/lvgl_bsp.h"

extern "C" {
LV_FONT_DECLARE(rlcd_chinese_20)
}

static constexpr char kDisplayText[] = "你好，世界！";
static constexpr int kScreenWidth = 400;
static constexpr int kScreenHeight = 300;

static DisplayPort rlcd(12, 11, 5, 40, 41, kScreenWidth, kScreenHeight);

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

void setup() {
  Serial.begin(115200);
  rlcd.RLCD_Init();
  Lvgl_PortInit(kScreenWidth, kScreenHeight, flushDisplay);

  if (Lvgl_lock(-1)) {
    lv_obj_t *screen = lv_screen_active();
    lv_obj_set_style_bg_color(screen, lv_color_white(), LV_PART_MAIN);
    lv_obj_set_style_bg_opa(screen, LV_OPA_COVER, LV_PART_MAIN);

    lv_obj_t *label = lv_label_create(screen);
    lv_obj_set_width(label, LV_PCT(95));
    lv_label_set_long_mode(label, LV_LABEL_LONG_MODE_CLIP);
    lv_label_set_text_static(label, kDisplayText);
    lv_obj_set_style_text_color(label, lv_color_black(), LV_PART_MAIN);
    lv_obj_set_style_text_font(label, &rlcd_chinese_20, LV_PART_MAIN);
    lv_obj_set_style_text_align(label, LV_TEXT_ALIGN_CENTER, LV_PART_MAIN);
    lv_obj_center(label);

    lv_refr_now(lv_display_get_default());
    Lvgl_unlock();
    Serial.printf("RLCD text frame queued: %s\n", kDisplayText);
  }
}

void loop() {
  delay(1000);
}
