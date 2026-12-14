from __future__ import annotations

import json
import math
import os
import struct
import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Tuple


def measure_audio_rms(audio_path: str, t0: float = 0.0, t1: Optional[float] = None) -> float:
    """Decode audio slice to 16 kHz mono PCM via ffmpeg and return normalized RMS [0..1]."""
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{t0:.6f}"]
    if t1 is not None:
        cmd += ["-t", f"{max(0.01, t1 - t0):.6f}"]
    cmd += ["-i", audio_path, "-ac", "1", "-ar", "16000", "-f", "s16le", "-"]
    raw = subprocess.check_output(cmd)
    if not raw or len(raw) < 2:
        return 0.0
    xs = struct.unpack(f"<{len(raw) // 2}h", raw)
    return math.sqrt(sum(x * x for x in xs) / len(xs)) / 32768.0


def build_vocal_envelope(
    vocals_audio_path: str,
    out_json_path: str,
    fps: int = 24,
    silence_threshold: float = 0.012,
) -> Dict:
    """Compute 24fps RMS, ZCR, and silence-gated syllable envelope directly from isolated vocals."""
    raw = subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", vocals_audio_path,
        "-ac", "1", "-ar", "16000", "-f", "s16le", "-",
    ])
    samples = [x / 32768.0 for x in struct.unpack(f"<{len(raw) // 2}h", raw)]
    sr = 16000
    hop = sr / float(fps)
    n_frames = int(math.ceil(len(samples) / hop))

    rms_list: List[float] = []
    zcr_list: List[float] = []
    for f in range(n_frames):
        a = int(f * hop)
        b = min(len(samples), int((f + 1) * hop))
        seg = samples[a:b]
        if not seg:
            rms_list.append(0.0)
            zcr_list.append(0.12)
            continue
        r = math.sqrt(sum(x * x for x in seg) / len(seg))
        zc = sum(1 for i in range(1, len(seg)) if (seg[i] >= 0) != (seg[i - 1] >= 0)) / max(1, len(seg) - 1)
        rms_list.append(round(r, 5))
        zcr_list.append(round(zc, 5))

    syll_list: List[float] = []
    for f in range(n_frames):
        r = rms_list[f]
        if r < silence_threshold:
            syll_list.append(0.0)
        else:
            lo = max(0, f - 18)
            hi = min(n_frames, f + 18)
            loc_pk = max(0.045, max(rms_list[lo:hi]))
            val = max(0.0, min(1.0, (r - (silence_threshold * 0.85)) / max(1e-4, loc_pk - (silence_threshold * 0.85))))
            syll_list.append(round(val ** 0.72, 4))

    payload = {
        "fps": fps,
        "frames": n_frames,
        "duration_sec": round(len(samples) / float(sr), 3),
        "silence_threshold": silence_threshold,
        "rms": rms_list,
        "zcr": zcr_list,
        "syllable": syll_list,
    }
    Path(out_json_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_json_path).write_text(json.dumps(payload), encoding="utf-8")
    return payload


def slice_shot_audio(
    vocals_audio_path: str,
    out_mp3_path: str,
    t0: float,
    dur_sec: float,
    is_silent: bool = False,
    tail_mute_after_sec: Optional[float] = None,
    gate_threshold: float = 0.014,
) -> Tuple[float, Optional[float]]:
    """Slice isolated vocal audio (or pure digital silence) for a shot and return verified RMS."""
    Path(out_mp3_path).parent.mkdir(parents=True, exist_ok=True)
    actual_dur = max(2.0, dur_sec)

    if is_silent:
        subprocess.run([
            "ffmpeg", "-y", "-v", "error",
            "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
            "-t", f"{actual_dur:.6f}", "-c:a", "libmp3lame", "-b:a", "192k",
            out_mp3_path,
        ], check=True)
        return measure_audio_rms(out_mp3_path), 0.0

    af = f"agate=threshold={gate_threshold}:ratio=20:attack=5:release=35"
    if tail_mute_after_sec is not None:
        af += f",volume=enable='gte(t,{tail_mute_after_sec:.3f})':volume=0"

    subprocess.run([
        "ffmpeg", "-y", "-v", "error",
        "-ss", f"{t0:.6f}", "-t", f"{actual_dur:.6f}", "-i", vocals_audio_path,
        "-af", af, "-c:a", "libmp3lame", "-b:a", "192k",
        out_mp3_path,
    ], check=True)

    overall_rms = measure_audio_rms(out_mp3_path)
    tail_rms = None
    if tail_mute_after_sec is not None and tail_mute_after_sec + 0.08 < actual_dur:
        tail_rms = measure_audio_rms(out_mp3_path, tail_mute_after_sec + 0.06, actual_dur - 0.04)
    return overall_rms, tail_rms
