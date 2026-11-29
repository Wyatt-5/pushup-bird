"""下载并解压语音识别用的离线模型（Vosk 中文小模型）。

仓库里如果已经带了模型，就不需要跑这个脚本。
只在你 clone 下来发现 assets/models/vosk-model-small-cn-0.22 不存在时才需要。

运行：
    python tools/fetch_vosk_model.py
"""
from __future__ import annotations

import os
import sys
import urllib.request
import zipfile

URL = "https://alphacephei.com/vosk/models/vosk-model-small-cn-0.22.zip"
NAME = "vosk-model-small-cn-0.22"

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODELS_DIR = os.path.join(HERE, "assets", "models")


def main() -> int:
    target = os.path.join(MODELS_DIR, NAME)
    if os.path.isdir(target):
        print(f"模型已存在：{target}")
        return 0

    os.makedirs(MODELS_DIR, exist_ok=True)
    zip_path = os.path.join(MODELS_DIR, NAME + ".zip")

    print(f"下载 {URL}")
    print("约 42MB，请耐心等待……")

    def report(block: int, size: int, total: int) -> None:
        if total > 0:
            done = min(100.0, block * size * 100.0 / total)
            sys.stdout.write(f"\r  {done:5.1f}%")
            sys.stdout.flush()

    urllib.request.urlretrieve(URL, zip_path, reporthook=report)
    print("\n解压……")

    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(MODELS_DIR)

    os.remove(zip_path)
    print(f"完成：{target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
