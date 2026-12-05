#pragma once

#include "src/ExternLib/codec_board/codec_board.h"
#include "src/ExternLib/codec_board/codec_init.h"
#include "i2c_bsp.h"

// Minimal recording-only adaptation of Waveshare's 07_Audio_Test CodecPort.
class CodecPort {
private:
  esp_codec_dev_handle_t record_ = NULL;
  bool ready_ = false;

public:
  CodecPort(I2cMasterBus &i2cbus, const char *board_name);

  bool CodecPort_IsReady() const;
  int CodecPort_OpenRecord(int sample_rate, int channel, int bits_per_sample);
  void CodecPort_SetMicGain(float db_value);
  int CodecPort_EchoRead(void *ptr, int ptr_len);
};
