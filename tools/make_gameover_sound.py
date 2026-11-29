"""合成"撞击后坠落"的结束尾音（duing～）。

运行：
    python tools/make_gameover_sound.py

输出：
    assets/audio/gameover.wav   （约 1.6 秒）
"""
from __future__ import annotations

import math
import os
import wave

import numpy as np

SR = 44100


def main() -> int:
    dur = 1.6
    n = int(dur * SR)
    t = np.arange(n) / SR

    # 音高从 G4 一路滑到 C3，像卡通片里"掉下去"的声音
    f0, f1 = 392.0, 130.0
    freq = f1 + (f0 - f1) * np.exp(-t * 3.2)
    phase = 2 * math.pi * np.cumsum(freq) / SR

    # 三个泛音叠出金属/铃铛感
    sig = (
        np.sin(phase) * 1.00
        + np.sin(phase * 2.01) * 0.45
        + np.sin(phase * 3.02) * 0.22
    )

    # 包络：极短起音 + 指数衰减
    attack = np.clip(t / 0.004, 0.0, 1.0)
    decay = np.exp(-t * 2.1)
    sig = sig * attack * decay * 0.55

    # 尾部加一点下滑颤音，收尾更"duing"
    wobble = np.sin(2 * math.pi * 7.0 * t) * np.exp(-t * 1.2) * 0.06
    sig = sig * (1.0 + wobble)

    # 淡出，避免尾巴被切断
    fade = int(0.12 * SR)
    sig[-fade:] *= np.linspace(1.0, 0.0, fade)

    peak = float(np.max(np.abs(sig))) or 1.0
    sig = sig / peak * 0.8

    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out = os.path.join(here, "assets", "audio", "gameover.wav")
    data = (sig * 32767).astype(np.int16)
    stereo = np.repeat(data.reshape(-1, 1), 2, axis=1).reshape(-1)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with wave.open(out, "wb") as fp:
        fp.setnchannels(2)
        fp.setsampwidth(2)
        fp.setframerate(SR)
        fp.writeframes(stereo.tobytes())

    print(f"wrote {out}  ({dur}s, {os.path.getsize(out)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
