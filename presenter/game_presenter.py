"""表现层（MVP 中的 Presenter）。

只做四件事：
  1. 从 ControlSource 取控制量；
  2. 交给 GameModel 推进逻辑（含开局倒计时、死亡动画）；
  3. 处理音效时序（撞击 / 坠落 / 结算尾音）；
  4. 把快照与 HUD 交给 View 渲染。
它不 import pygame，也不知道游戏规则和画法。
"""
from __future__ import annotations

import math
from typing import Dict

import config
from control.base import ControlSource, ControlState
from core.game_model import GameModel


class GamePresenter:
    def __init__(self, model: GameModel, control: ControlSource, view,
                 audio=None, voice=None) -> None:
        self.model = model
        self.control = control
        self.view = view
        self.audio = audio
        self.voice = voice
        self.running: bool = True
        self.started: bool = False
        self.countdown: float = 0.0
        self.debug_eyes: bool = bool(getattr(config, "SHOW_LANDMARKS", False))
        self.warn_frames: int = 0

        self._prev_game_over: bool = False
        self._die_sfx: bool = False
        self._sting_sfx: bool = False

        self._state = ControlState(mode=control.mode)

    # ------------------------------------------------------------------
    def run(self) -> None:
        self.control.start()
        try:
            while self.running:
                dt = self.view.tick(config.FPS)
                self._handle_events()
                self._update(dt)
                self.view.render(self.model.snapshot(), self._hud())
        finally:
            for closable in (self.voice, self.audio):
                if closable is not None:
                    try:
                        closable.close()
                    except Exception:
                        pass
            self.control.close()
            self.view.close()

    # ------------------------------------------------------------------
    def _handle_events(self) -> None:
        for command in self.view.poll_events():
            if command == "quit":
                self.running = False
            elif command == "confirm":
                self._on_confirm()
            elif command == "restart":
                self._restart()
            elif command == "toggle_debug":
                self.debug_eyes = not self.debug_eyes
            elif command == "rotate_camera" and not self.started:
                if self.control.rotate_camera():
                    self._state = ControlState(mode=self.control.mode, pose_visible=False)

    def _on_confirm(self) -> None:
        if self.model.game_over:
            self._restart()
            return
        if self.started:
            return
        if self._can_start():
            self.started = True
            self.countdown = config.COUNTDOWN_SECONDS
            if self.audio is not None:
                self.audio.start_bgm()
        else:
            self.warn_frames = 120

    def _can_start(self) -> bool:
        if self._state.mode == "键盘":
            return True
        return self._state.pose_visible is True

    def _restart(self) -> None:
        self.model.reset()
        self.control.reset()
        self.started = False
        self.countdown = 0.0
        self.warn_frames = 0
        self._prev_game_over = False
        self._die_sfx = False
        self._sting_sfx = False
        if self.audio is not None:
            self.audio.stop_bgm()

    # ------------------------------------------------------------------
    def _update(self, dt: float) -> None:
        if self.warn_frames > 0:
            self.warn_frames -= 1

        if self.voice is not None:
            try:
                if self.voice.consume():
                    self._on_confirm()
            except Exception:
                pass

        up, down = self.view.read_move_keys()
        self._state = self.control.step(dt, up=up, down=down)

        if not self.started:
            # 准备界面：仅更新小鸟位置
            self.model.follow(dt, self._state.pointer_x, self._state.pointer_y)
        elif self.model.game_over:
            # 结束后只推进死亡动画
            self.model.step(dt, self._state.target_height,
                            self._state.pointer_x, self._state.pointer_y,
                            self._state.wave_center_y)
        elif self.countdown > 0:
            # 倒计时阶段：世界静止，允许继续调整姿势
            self.countdown = max(0.0, self.countdown - dt)
            self.model.follow(dt, self._state.pointer_x, self._state.pointer_y)
        else:
            self.model.step(
                dt,
                self._state.target_height,
                self._state.pointer_x,
                self._state.pointer_y,
                self._state.wave_center_y,
            )

        self._handle_audio_events()

    def _handle_audio_events(self) -> None:
        """撞击 -> 坠落 -> 结算尾音，三段音效按时序播放。"""
        model = self.model
        over = model.game_over

        if over and not self._prev_game_over:
            self._die_sfx = False
            self._sting_sfx = False
            if self.audio is not None:
                self.audio.stop_bgm()
                self.audio.play("hit")

        if over:
            if not self._die_sfx and model.death_t >= 0.35:
                self._die_sfx = True
                if self.audio is not None:
                    self.audio.play("die")
            if not self._sting_sfx and model.death_t >= config.GAMEOVER_PANEL_DELAY:
                self._sting_sfx = True
                if self.audio is not None:
                    self.audio.play("gameover")

        self._prev_game_over = over

    # ------------------------------------------------------------------
    def _hud(self) -> Dict:
        s = self._state
        if s.mode == "摄像头" and s.arm_in_frame is False:
            form_text = "手臂不在画面内"
            form_ok = False
        elif s.elbow_angle is None:
            form_text = "姿势  --（键盘模式）" if s.mode == "键盘" else ""
            form_ok = True
        else:
            form_text = f"手肘 {s.elbow_angle:.0f}°"
            form_ok = bool(s.form_ok)

        mode_text = s.mode
        if s.pose_visible is True:
            mode_text = f"{s.mode}·已识别"
        elif s.pose_visible is False:
            mode_text = f"{s.mode}·未识别"

        voice_status = ""
        if self.voice is not None:
            status = getattr(self.voice, "status", "")
            backend = getattr(self.voice, "backend", "")
            if backend == "vosk":
                voice_status = f"离线 · {status}" if status else "离线就绪"
            elif backend == "google":
                voice_status = f"在线 · {status}（需要能访问 Google）" if status else "在线就绪"
            else:
                voice_status = status

        return {
            "mode": mode_text,
            "camera_frame": s.camera_frame,
            "camera_frame_seq": s.camera_frame_seq,
            "pushup_count": s.pushup_count,
            "amplitude": s.amplitude,
            "form_text": form_text,
            "form_ok": form_ok,
            "started": self.started,
            "countdown": int(math.ceil(self.countdown)) if self.countdown > 0 else 0,
            "show_panel": (not self.model.game_over)
            or self.model.death_t >= config.GAMEOVER_PANEL_DELAY,
            "can_start": self._can_start(),
            "warn": self.warn_frames > 0,
            "voice_status": voice_status,
            "pose_points": s.pose_points,
            "eye_points": s.eye_points,
            "arm_chains": s.arm_chains,
            "arm_in_frame": s.arm_in_frame,
            "debug_eyes": self.debug_eyes,
        }
