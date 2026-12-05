#include "VoiceRecorder.h"

#include <atomic>
#include <string.h>

#include <esp_heap_caps.h>
#include <esp_timer.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>

#include "codec_bsp.h"

namespace tennis_voice {
namespace {

constexpr int kSampleRate = 16000;
constexpr int kChannels = 2;
constexpr int kBitsPerSample = 16;
constexpr size_t kMaxFrames = kSampleRate * 5;
constexpr size_t kMinFrames = kSampleRate * 4 / 10;
// Allow eleven more audio chunks for the final syllable after BOOT release.
constexpr size_t kTailFrames = kSampleRate * 176 / 1000;
constexpr size_t kChunkFrames = 256;
constexpr size_t kBufferBytes = kMaxFrames * kChannels * sizeof(int16_t);
constexpr int64_t kCaptureDeadlineUs = 5400000;

std::atomic<CaptureState> state{CaptureState::Idle};
std::atomic<bool> stopRequested{false};
TaskHandle_t recorderTask = nullptr;
int16_t* pcm = nullptr;
size_t monoBytes = 0;

bool captureClip() {
  if (stopRequested.load(std::memory_order_acquire)) {
    return false;
  }

  // Keep the board-specific codec initialization in the worker and open only
  // the recording device for each clip.
  static I2cMasterBus bus(14, 13, 0);
  static CodecPort codec(bus, "S3_RLCD_4_2");
  if (!codec.CodecPort_IsReady() || stopRequested.load(std::memory_order_acquire)) {
    return false;
  }

  pcm = static_cast<int16_t*>(heap_caps_malloc(kBufferBytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
  if (pcm == nullptr) {
    return false;
  }

  if (codec.CodecPort_OpenRecord(kSampleRate, kChannels, kBitsPerSample) != ESP_CODEC_DEV_OK) {
    esp_codec_dev_close(get_record_handle());
    return false;
  }
  codec.CodecPort_SetMicGain(35);
  if (stopRequested.load(std::memory_order_acquire)) {
    esp_codec_dev_close(get_record_handle());
    return false;
  }

  state.store(CaptureState::Recording, std::memory_order_release);
  const int64_t deadline = esp_timer_get_time() + kCaptureDeadlineUs;
  size_t frames = 0;
  size_t limit = kMaxFrames;
  bool sawRelease = false;
  bool complete = true;

  while (frames < limit) {
    if (!sawRelease && stopRequested.load(std::memory_order_acquire)) {
      sawRelease = true;
      const size_t tail = frames + kTailFrames;
      limit = tail < limit ? tail : limit;
    }

    const size_t remaining = limit - frames;
    const size_t chunk = remaining < kChunkFrames ? remaining : kChunkFrames;
    const size_t bytes = chunk * kChannels * sizeof(int16_t);
    if (esp_timer_get_time() >= deadline ||
        codec.CodecPort_EchoRead(pcm + frames * kChannels, static_cast<int>(bytes)) != ESP_CODEC_DEV_OK) {
      complete = false;
      break;
    }
    frames += chunk;
  }
  esp_codec_dev_close(get_record_handle());

  if (!complete || frames < kMinFrames) {
    return false;
  }

  uint64_t energy[kChannels] = {};
  for (size_t frame = 0; frame < frames; ++frame) {
    for (size_t channel = 0; channel < kChannels; ++channel) {
      const int32_t sample = pcm[frame * kChannels + channel];
      energy[channel] += static_cast<uint64_t>(sample * sample);
    }
  }
  const size_t channel = energy[1] > energy[0] ? 1 : 0;
  for (size_t frame = 0; frame < frames; ++frame) {
    pcm[frame] = pcm[frame * kChannels + channel];
  }
  monoBytes = frames * sizeof(*pcm);
  memset(pcm + frames, 0, kBufferBytes - monoBytes);
  return true;
}

void recordClips(void*) {
  for (;;) {
    ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
    const bool ready = captureClip();
    if (!ready && pcm != nullptr) {
      memset(pcm, 0, kBufferBytes);
      heap_caps_free(pcm);
      pcm = nullptr;
    }
    state.store(ready ? CaptureState::Ready : CaptureState::Error, std::memory_order_release);
  }
}

}  // namespace

bool startCapture() {
  if (captureState() != CaptureState::Idle) {
    return false;
  }
  if (recorderTask == nullptr && xTaskCreate(recordClips, "voiceCapture", 6144, nullptr, 1, &recorderTask) != pdPASS) {
    state.store(CaptureState::Error, std::memory_order_release);
    return false;
  }
  stopRequested.store(false, std::memory_order_release);
  state.store(CaptureState::Starting, std::memory_order_release);
  xTaskNotifyGive(recorderTask);
  return true;
}

void stopCapture() {
  const CaptureState current = captureState();
  if (current == CaptureState::Starting || current == CaptureState::Recording) {
    stopRequested.store(true, std::memory_order_release);
  }
}

CaptureState captureState() {
  return state.load(std::memory_order_acquire);
}

const uint8_t* capturedPcm() {
  return captureState() == CaptureState::Ready ? reinterpret_cast<const uint8_t*>(pcm) : nullptr;
}

size_t capturedLength() {
  return captureState() == CaptureState::Ready ? monoBytes : 0;
}

void clearCapture() {
  const CaptureState current = captureState();
  if (current != CaptureState::Ready && current != CaptureState::Error) {
    return;
  }
  if (pcm != nullptr) {
    memset(pcm, 0, monoBytes);
    heap_caps_free(pcm);
    pcm = nullptr;
  }
  monoBytes = 0;
  state.store(CaptureState::Idle, std::memory_order_release);
}

}  // namespace tennis_voice
