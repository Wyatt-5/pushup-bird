"""语音触发：说「开始」来开始游戏。

三条识别路线，按顺序自动选择：

  1. **Windows 离线引擎（首选）**
     走系统自带的 zh-CN 语音识别器（System.Speech），
     完全不联网、不需要下模型、延迟 <1 秒。
     实现在 audio/asr_stream.ps1，用一份关键词语法把识别范围
     限制在「开始 / 开始游戏 / 启动」，所以又快又稳。

  2. **Vosk 离线（可选）**
     装了 vosk 且下载了中文小模型时使用，跨平台。
     模型：assets/models/vosk-model-small-cn-0.22/

  3. **Google 在线（兜底）**
     前两者都不可用时使用，需要能够访问 Google 的语音接口。
"""
from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from typing import Callable, Optional

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASR_SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "asr_stream.ps1")
VOSK_MODEL_DIR = os.path.join(_ROOT, "assets", "models", "vosk-model-small-cn-0.22")
GRAMMAR = json.dumps(["开始", "开始游戏", "开始吧", "启动", "[unk]"], ensure_ascii=False)
SAMPLERATE = 16000


class VoiceStartListener:
    KEYWORDS = ("开始", "启动", "start", "go")

    def __init__(
        self,
        keyword: str = "开始",
        chunk_seconds: float = 1.8,
        samplerate: int = SAMPLERATE,
        should_listen: Optional[Callable[[], bool]] = None,
    ) -> None:
        self.keyword = keyword
        self.chunk_seconds = chunk_seconds
        self.samplerate = samplerate
        self.should_listen = should_listen

        self.available: bool = False
        self.backend: str = ""
        self.error: str = ""
        self.last_text: str = ""
        self.status: str = "未启动"

        self._triggered = False
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

        self._sd = None
        self._sr = None
        self._recognizer = None

    # ------------------------------------------------------------------
    def start(self) -> bool:
        if self._init_windows():
            self.backend = "windows"
        elif self._init_vosk():
            self.backend = "vosk"
        elif self._init_google():
            self.backend = "google"
        else:
            self.status = "不可用"
            return False

        self.available = True
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="voice-listener", daemon=True)
        self._thread.start()
        return True

    # ------------------------------------------------------------------
    # 后端初始化
    # ------------------------------------------------------------------
    def _init_windows(self) -> bool:
        """Windows 自带中文识别器 —— 无需联网、无需模型。"""
        if os.name != "nt" or not os.path.exists(ASR_SCRIPT):
            return False
        try:
            out = subprocess.run(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                 "-Command",
                 "Add-Type -AssemblyName System.Speech; "
                 "([System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers() | "
                 "Where-Object { $_.Culture.Name -eq 'zh-CN' }).Count"],
                capture_output=True, text=True, timeout=20,
            )
            if "1" not in (out.stdout or ""):
                self.error = "系统没有中文语音识别器"
                return False
        except Exception as exc:
            self.error = f"检测系统识别器失败：{exc}"
            return False
        return True

    def _init_vosk(self) -> bool:
        try:
            import vosk
        except ImportError:
            return False
        if not os.path.isdir(VOSK_MODEL_DIR):
            return False
        try:
            vosk.SetLogLevel(-1)
            model = vosk.Model(VOSK_MODEL_DIR)
            self._recognizer = vosk.KaldiRecognizer(model, self.samplerate, GRAMMAR)
            return True
        except Exception as exc:
            self.error = f"Vosk 初始化失败：{exc}"
            return False

    def _init_google(self) -> bool:
        try:
            import speech_recognition as sr
            import sounddevice as sd
        except ImportError:
            return False
        try:
            sd.query_devices(kind="input")
        except Exception:
            return False
        self._sr = sr
        self._sd = sd
        self._recognizer = sr.Recognizer()
        return True

    # ------------------------------------------------------------------
    def _go(self) -> bool:
        try:
            return bool(self.should_listen()) if self.should_listen else True
        except Exception:
            return False

    def _loop(self) -> None:
        if self.backend == "windows":
            self._loop_windows()
        elif self.backend == "vosk":
            self._loop_vosk()
        else:
            self._loop_google()

    # ------------------------------------------------------------------
    # Windows 引擎（子进程）
    # ------------------------------------------------------------------
    def _loop_windows(self) -> None:
        # 设置 PUSHBIRD_ASR_WAV 可改用音频文件做离线自测
        test_wav = os.environ.get("PUSHBIRD_ASR_WAV", "")
        while not self._stop.is_set():
            # 开局后挂起识别，避免游戏过程中一直占用麦克风
            if not self._go():
                self.status = "待机"
                time.sleep(0.3)
                continue

            cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ASR_SCRIPT]
            if test_wav:
                cmd += ["-WaveFile", test_wav]

            self.status = "启动离线识别…"
            try:
                proc = subprocess.Popen(
                    cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    text=True, encoding="utf-8", errors="ignore", bufsize=1,
                )
            except Exception as exc:
                self.error = f"启动识别进程失败：{exc}"
                self.status = "不可用"
                return

            try:
                for line in proc.stdout:
                    if self._stop.is_set():
                        break
                    line = line.strip()
                    if not line:
                        continue

                    if line.startswith("READY"):
                        self.status = "正在听…"
                    elif line.startswith("RESULT:"):
                        text = line[len("RESULT:"):].strip()
                        if not text:
                            continue
                        self.last_text = text
                        if self._go():
                            self.status = f"听到「{text}」"
                            if any(k in text for k in self.KEYWORDS):
                                self._triggered = True
                                time.sleep(0.8)
                    elif line.startswith("TICK"):
                        # 心跳：趁机检查该不该继续听
                        if not self._go():
                            break
                    elif line.startswith("ERROR:"):
                        self.error = line
                        self.status = "不可用"
            except Exception as exc:
                self.error = f"读取识别输出失败：{exc}"
            finally:
                try:
                    proc.terminate()
                except Exception:
                    pass

            if self._stop.is_set():
                break
            time.sleep(1.0)   # 进程意外退出就重启

    # ------------------------------------------------------------------
    # Vosk 离线
    # ------------------------------------------------------------------
    def _loop_vosk(self) -> None:
        try:
            import sounddevice as sd
        except ImportError:
            return

        block = 4000
        try:
            stream = sd.RawInputStream(samplerate=self.samplerate, blocksize=block,
                                       dtype="int16", channels=1)
            stream.start()
        except Exception as exc:
            self.error = f"打开麦克风失败：{exc}"
            self.status = "麦克风被占用"
            return

        try:
            while not self._stop.is_set():
                if not self._go():
                    self.status = "待机"
                    time.sleep(0.15)
                    continue

                data, _ = stream.read(block)
                raw = bytes(data)
                if self._recognizer.AcceptWaveform(raw):
                    text = json.loads(self._recognizer.Result()).get("text", "")
                else:
                    text = json.loads(self._recognizer.PartialResult()).get("partial", "")

                text = text.replace(" ", "")
                if not text:
                    self.status = "正在听…"
                    continue

                self.last_text = text
                self.status = f"听到「{text}」"
                if any(k in text for k in self.KEYWORDS):
                    self._triggered = True
                    self._recognizer.Reset()
                    time.sleep(0.6)
        finally:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Google 在线兜底
    # ------------------------------------------------------------------
    def _loop_google(self) -> None:
        while not self._stop.is_set():
            if not self._go():
                self.status = "待机"
                time.sleep(0.2)
                continue

            self.status = "正在听…"
            try:
                frames = int(self.chunk_seconds * self.samplerate)
                data = self._sd.rec(frames, samplerate=self.samplerate,
                                    channels=1, dtype="int16")
                self._sd.wait()
            except Exception as exc:
                self.error = f"录音失败：{exc}"
                time.sleep(0.5)
                continue

            audio = self._sr.AudioData(data.tobytes(), self.samplerate, 2)
            self.status = "识别中…"
            try:
                text = self._recognizer.recognize_google(audio, language="zh-CN")
            except Exception as exc:
                self.status = "识别失败（可能需要网络）"
                self.error = type(exc).__name__
                continue

            self.last_text = text
            self.status = f"听到「{text}」"
            if any(k in text.replace(" ", "") for k in self.KEYWORDS):
                self._triggered = True
                time.sleep(1.0)

    # ------------------------------------------------------------------
    def consume(self) -> bool:
        if self._triggered:
            self._triggered = False
            return True
        return False

    def close(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=3.0)
            self._thread = None
