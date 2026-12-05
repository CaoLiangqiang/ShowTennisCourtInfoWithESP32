#pragma once

#include <stddef.h>
#include <stdint.h>

namespace tennis_voice {

enum class CaptureState { Idle, Starting, Recording, Ready, Error };

// Start, stop, and clear are called by the UI task. Audio I/O runs on its own task.
bool startCapture();
void stopCapture();
CaptureState captureState();

// Ready exposes 16 kHz, signed 16-bit little-endian mono PCM. Wait for all readers
// to finish before clearing the terminal state and releasing the buffer.
const uint8_t* capturedPcm();
size_t capturedLength();
void clearCapture();

}  // namespace tennis_voice
