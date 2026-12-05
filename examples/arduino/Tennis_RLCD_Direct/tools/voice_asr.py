#!/usr/bin/env python3
"""Recognize one short Mandarin PCM recording on the VPS."""

import argparse
from array import array
import os
from pathlib import Path
import sys


SAMPLE_RATE = 16_000
MIN_PCM_BYTES = 12_800
MAX_PCM_BYTES = 160_000
MIN_SIGNAL_RMS = 64  # Signed PCM16 units, about -54 dBFS.
MODEL_FILES = {
    "tokens": "tokens.txt",
    "encoder": "encoder-epoch-99-avg-1.int8.onnx",
    "decoder": "decoder-epoch-99-avg-1.onnx",
    "joiner": "joiner-epoch-99-avg-1.int8.onnx",
}


def recognize(pcm: bytes, model: Path) -> str:
    """Decode one clip with the small Zipformer Mandarin model."""
    model_paths = {name: str(model / file) for name, file in MODEL_FILES.items()}
    if not all(Path(file).is_file() for file in model_paths.values()):
        raise FileNotFoundError("Voice recognition model is incomplete")
    samples = array("h")
    samples.frombytes(pcm)
    if sys.byteorder != "little":
        samples.byteswap()
    if not samples:
        return ""

    # Ignore DC offset so a quiet recording can request a retry without running ASR.
    count = len(samples)
    mean = sum(samples) / count
    mean_square = sum(sample * sample for sample in samples) / count
    if mean_square - mean * mean < MIN_SIGNAL_RMS**2:
        return ""

    os.environ["OMP_NUM_THREADS"] = "1"
    import sherpa_onnx

    recognizer = sherpa_onnx.OnlineRecognizer.from_transducer(
        **model_paths,
        num_threads=1,
        sample_rate=SAMPLE_RATE,
        feature_dim=80,
        enable_endpoint_detection=False,
        decoding_method="greedy_search",
        model_type="zipformer",
        provider="cpu",
    )
    stream = recognizer.create_stream()
    stream.accept_waveform(SAMPLE_RATE, [sample / 32768 for sample in samples])
    stream.accept_waveform(SAMPLE_RATE, [0.0] * (SAMPLE_RATE // 2))
    stream.input_finished()
    while recognizer.is_ready(stream):
        recognizer.decode_stream(stream)
    return "".join(recognizer.get_result(stream).split())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    args = parser.parse_args()
    pcm = sys.stdin.buffer.read(MAX_PCM_BYTES + 1)
    if len(pcm) % 2 or not MIN_PCM_BYTES <= len(pcm) <= MAX_PCM_BYTES:
        return 2

    # Native runtime diagnostics stay out of this transcript-only protocol.
    with os.fdopen(os.dup(sys.stdout.fileno()), "wb") as output, open(os.devnull, "wb") as quiet:
        os.dup2(quiet.fileno(), sys.stdout.fileno())
        os.dup2(quiet.fileno(), sys.stderr.fileno())
        try:
            transcript = recognize(pcm, args.model)
        except Exception:
            return 1
        if transcript:
            output.write((transcript + "\n").encode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
