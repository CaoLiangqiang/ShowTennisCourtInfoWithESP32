#include "codec_bsp.h"

CodecPort::CodecPort(I2cMasterBus &i2cbus, const char *board_name) {
  // The bus has already been constructed with the vendor's SCL/SDA pins.
  // Keep the parameter to preserve the original BSP construction sequence.
  (void)i2cbus;
  set_codec_board_type(board_name);

  codec_init_cfg_t codec_cfg = {};
  codec_cfg.in_mode = CODEC_I2S_MODE_TDM;
  codec_cfg.out_mode = CODEC_I2S_MODE_TDM;
  codec_cfg.in_use_tdm = false;
  codec_cfg.reuse_dev = false;
  if (init_codec(&codec_cfg) != 0) {
    return;
  }

  record_ = get_record_handle();
  ready_ = record_ != NULL;
}

bool CodecPort::CodecPort_IsReady() const {
  return ready_;
}

int CodecPort::CodecPort_OpenRecord(int sample_rate, int channel, int bits_per_sample) {
  if (!ready_) {
    return ESP_CODEC_DEV_WRONG_STATE;
  }
  esp_codec_dev_sample_info_t format = {};
  format.sample_rate = sample_rate;
  format.channel = channel;
  format.bits_per_sample = bits_per_sample;
  return esp_codec_dev_open(record_, &format);
}

void CodecPort::CodecPort_SetMicGain(float db_value) {
  if (ready_) {
    esp_codec_dev_set_in_gain(record_, db_value);
  }
}

int CodecPort::CodecPort_EchoRead(void *ptr, int ptr_len) {
  if (!ready_) {
    return ESP_CODEC_DEV_WRONG_STATE;
  }
  return esp_codec_dev_read(record_, ptr, ptr_len);
}
