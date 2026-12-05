/*
 * RLCD_USB_Audio
 *
 * Capture three seconds from the ESP32-S3-RLCD-4.2 ES7210 microphone codec
 * after receiving the ASCII command 'R' on the native USB CDC serial port.
 * The following protocol is intentionally binary-safe: no text is written
 * between the PCM header and its 192000-byte payload.
 */

#include <Arduino.h>
#include <esp_heap_caps.h>

#include "codec_bsp.h"
#include "i2c_bsp.h"

namespace {
constexpr uint32_t kSampleRate = 16000;
constexpr uint8_t kChannels = 2;
constexpr uint8_t kBitsPerSample = 16;
constexpr size_t kSeconds = 3;
constexpr size_t kPcmBytes = kSampleRate * kChannels * (kBitsPerSample / 8) * kSeconds;
constexpr size_t kCaptureChunkBytes = 1024;
constexpr size_t kUsbWriteChunkBytes = 1024;

// This is the vendor BSP's I2C configuration for the two codecs (SCL=14, SDA=13).
I2cMasterBus g_i2c_bus(14, 13, 0);
CodecPort *g_codec = nullptr;
uint8_t *g_pcm = nullptr;
bool g_ready = false;

void sendError(const char *reason) {
  Serial.print("RLCD_ERROR ");
  Serial.println(reason);
  Serial.flush();
}

bool capturePcm() {
  // Announce before the first I2S read so the host can make its reference sound.
  Serial.print("RLCD_RECORDING\n");
  Serial.flush();

  for (size_t offset = 0; offset < kPcmBytes; offset += kCaptureChunkBytes) {
    const size_t bytes_to_read = min(kCaptureChunkBytes, kPcmBytes - offset);
    const int result = g_codec->CodecPort_EchoRead(g_pcm + offset, bytes_to_read);
    if (result != ESP_CODEC_DEV_OK) {
      sendError("read");
      return false;
    }
  }
  return true;
}

bool sendAll(const uint8_t *data, size_t length) {
  size_t offset = 0;
  while (offset < length) {
    const size_t chunk = min(kUsbWriteChunkBytes, length - offset);
    const size_t written = Serial.write(data + offset, chunk);
    if (written == 0) {
      return false;
    }
    offset += written;
  }
  Serial.flush();
  return true;
}

void recordAndTransmit() {
  if (!g_ready || g_pcm == nullptr) {
    sendError("init");
    return;
  }

  if (!capturePcm()) {
    return;
  }

  // The ES7210/I2S BSP is configured for two 16-bit slots. ESP32-S3 stores
  // those samples little-endian, and this writes that memory unchanged.
  Serial.print("RLCD_PCM 16000 2 16 192000\n");
  Serial.flush();
  if (!sendAll(g_pcm, kPcmBytes)) {
    // Do not print here: the receiver is already consuming a binary payload.
    // A USB disconnect simply leaves this capture incomplete.
  }
}
}  // namespace

void setup() {
  Serial.begin(921600);

  g_pcm = static_cast<uint8_t *>(heap_caps_malloc(kPcmBytes, MALLOC_CAP_SPIRAM));
  if (g_pcm == nullptr) {
    sendError("memory");
    return;
  }

  g_codec = new CodecPort(g_i2c_bus, "S3_RLCD_4_2");
  if (g_codec == nullptr || !g_codec->CodecPort_IsReady()) {
    sendError("codec");
    return;
  }

  if (g_codec->CodecPort_OpenRecord(kSampleRate, kChannels, kBitsPerSample) != ESP_CODEC_DEV_OK) {
    sendError("open");
    return;
  }
  g_codec->CodecPort_SetMicGain(35);
  g_ready = true;

  Serial.print("RLCD_READY\n");
  Serial.flush();
}

void loop() {
  if (Serial.available() > 0 && Serial.read() == 'R') {
    recordAndTransmit();
  }
}
