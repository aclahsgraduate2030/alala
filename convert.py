#!/usr/bin/env python3
"""
convert.py  -  video.mp4  ->  chunk_0.txt, chunk_1.txt, ... + manifest.json

Each chunk = 1 second of video:
    raw RGB bytes (R,G,B per pixel, row-major, top-left first)
    -> zlib.compress(level 9)
    -> Base64 text

Requirements:  pip install opencv-python
Usage:         python convert.py
"""

import base64
import json
import math
import os
import sys
import zlib

import cv2

# ============================== CONFIG ======================================
VIDEO_PATH = sys.argv[1] if len(sys.argv) > 1 else "video.mp4"
OUTPUT_DIR = sys.argv[2] if len(sys.argv) > 2 else "output"

WIDTH = int(os.environ.get("WIDTH", 256))
HEIGHT = int(os.environ.get("HEIGHT", 144))
FPS = int(os.environ.get("FPS", 60))     # 60 or 30

ZLIB_LEVEL = 9
MAX_CHUNK_MB = 1.0   # warn if a Base64 chunk is bigger than this
# ============================================================================


def write_chunk(index, frames):
    raw = b"".join(frames)
    compressed = zlib.compress(raw, ZLIB_LEVEL)
    encoded = base64.b64encode(compressed)
    with open(os.path.join(OUTPUT_DIR, f"chunk_{index}.txt"), "wb") as f:
        f.write(encoded)
    return len(raw), len(encoded)


def main():
    cap = cv2.VideoCapture(VIDEO_PATH)
    if not cap.isOpened():
        sys.exit(f"Could not open '{VIDEO_PATH}'")

    src_fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    src_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    max_out_frames = int(src_count / src_fps * FPS) if src_count > 0 else 10**9

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    print(f"Source: {src_fps:.3f} fps, {src_count} frames -> "
          f"{WIDTH}x{HEIGHT} @ {FPS} fps")

    batch = []
    chunk_index = 0
    out_index = 0          # frames emitted so far
    src_index = -1         # index of the last source frame read
    raw_frame = None       # last source frame read (BGR)
    rgb_bytes = None       # processed version of raw_frame (cached for duplicates)
    total_b64 = 0
    oversized = 0

    while out_index < max_out_frames:
        # Which source frame is closest in time to output frame `out_index`?
        needed = int(round(out_index * src_fps / FPS))
        if src_count > 0:
            needed = min(needed, src_count - 1)

        eof = False
        while src_index < needed:
            ok, frame = cap.read()
            if not ok:
                eof = True
                break
            src_index += 1
            raw_frame = frame
            rgb_bytes = None
        if eof or raw_frame is None:
            break

        if rgb_bytes is None:
            small = cv2.resize(raw_frame, (WIDTH, HEIGHT), interpolation=cv2.INTER_AREA)
            rgb_bytes = cv2.cvtColor(small, cv2.COLOR_BGR2RGB).tobytes()

        batch.append(rgb_bytes)
        out_index += 1

        if len(batch) == FPS:
            raw_len, b64_len = write_chunk(chunk_index, batch)
            total_b64 += b64_len
            if b64_len > MAX_CHUNK_MB * 1024 * 1024:
                oversized += 1
            print(f"chunk_{chunk_index}.txt  raw {raw_len/1e6:.2f} MB -> "
                  f"base64 {b64_len/1e6:.2f} MB")
            chunk_index += 1
            batch = []

    if batch:  # final partial chunk
        raw_len, b64_len = write_chunk(chunk_index, batch)
        total_b64 += b64_len
        if b64_len > MAX_CHUNK_MB * 1024 * 1024:
            oversized += 1
        print(f"chunk_{chunk_index}.txt  raw {raw_len/1e6:.2f} MB -> "
              f"base64 {b64_len/1e6:.2f} MB  (partial: {len(batch)} frames)")
        chunk_index += 1

    cap.release()

    manifest = {
        "totalChunks": chunk_index,
        "width": WIDTH,
        "height": HEIGHT,
        "fps": FPS,
        "totalFrames": out_index,
    }
    with open(os.path.join(OUTPUT_DIR, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=2)

    print(f"\nDone: {chunk_index} chunks, {out_index} frames, "
          f"{total_b64/1e6:.1f} MB total Base64 -> '{OUTPUT_DIR}/'")
    if oversized:
        print(f"WARNING: {oversized} chunk(s) exceed {MAX_CHUNK_MB} MB. "
              f"Lower FPS/resolution if Roblox HTTP responses fail or lag.")


if __name__ == "__main__":
    main()
