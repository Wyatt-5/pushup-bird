"""Tkinter 训练仪表盘视图（前端替换演示）。

与 PygameView 消费完全相同的数据（GameSnapshot + HUD），
只是把游戏画面换成"高度条 + 数值面板"，程序性质从游戏变成训练工具。
"""
from __future__ import annotations

import time
import tkinter as tk
from typing import Dict, List, Optional, Tuple

import config
from core.game_model import GameSnapshot

# 配色与游戏画面保持一致
BG = "#F4F1E8"
CARD = "#FFFCF0"
BORDER = "#7C5C3A"
TEXT = "#402E20"
MUTED = "#8A7460"
ACCENT = "#F5A623"
OK = "#4C9A52"
BAD = "#C85C54"
TRACK = "#E8E2D2"

TRACK_W = 460
TRACK_H = 400


class TkView:
    """Tkinter 实现的前端。接口与 PygameView 一致。"""

    def __init__(self, title: str = "俯卧撑训练 · 仪表盘") -> None:
        self.root = tk.Tk()
        self.root.title(title)
        self.root.configure(bg=BG)
        self.root.resizable(False, False)

        self._commands: List[str] = []
        self._held = set()
        self._last_time = time.perf_counter()
        self._scale = TRACK_H / float(config.SCREEN_H)

        self._build_ui()
        self._bind_keys()

    # ------------------------------------------------------------------
    # 界面
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        outer = tk.Frame(self.root, bg=BG, padx=16, pady=14)
        outer.pack()

        left = tk.Frame(outer, bg=BG)
        left.pack(side="left")

        self.canvas = tk.Canvas(
            left, width=TRACK_W, height=TRACK_H, bg=CARD,
            highlightthickness=2, highlightbackground=BORDER,
        )
        self.canvas.pack()

        self.hint = tk.Label(
            left, text="空格 开始    R 重开    F1 关节点    ESC 退出",
            bg=BG, fg=MUTED, font=("Microsoft YaHei UI", 10),
        )
        self.hint.pack(pady=(8, 0))

        right = tk.Frame(outer, bg=BG)
        right.pack(side="left", fill="y", padx=(18, 0))

        self.value_labels: Dict[str, tk.Label] = {}
        self._stat_card(right, "分数", "score", big=True)
        self._stat_card(right, "俯卧撑", "pushup", big=True)
        self._stat_card(right, "手肘", "elbow")
        self._stat_card(right, "速度", "speed")
        self._stat_card(right, "幅度", "amplitude")

        self.status = tk.Label(
            right, text="准备中", bg=CARD, fg=MUTED,
            font=("Microsoft YaHei UI", 11), width=18, height=2,
            relief="solid", bd=1,
        )
        self.status.pack(pady=(10, 0), fill="x")

        self._init_canvas_items()

    def _stat_card(self, parent: tk.Frame, label: str, key: str, big: bool = False) -> None:
        card = tk.Frame(parent, bg=CARD, highlightthickness=1,
                        highlightbackground=BORDER, padx=12, pady=6)
        card.pack(fill="x", pady=(0, 8))

        tk.Label(card, text=label, bg=CARD, fg=MUTED,
                 font=("Microsoft YaHei UI", 10)).pack(anchor="w")
        value = tk.Label(
            card, text="--", bg=CARD, fg=ACCENT if big else TEXT,
            font=("Microsoft YaHei UI", 26 if big else 16, "bold"),
        )
        value.pack(anchor="w")
        self.value_labels[key] = value

    def _init_canvas_items(self) -> None:
        c = self.canvas
        cx = TRACK_W // 2

        # 参考中线
        c.create_line(cx, 0, cx, TRACK_H, fill=TRACK, dash=(4, 6))

        # 缝隙带（绿色）
        self.gap_item = c.create_rectangle(
            0, 0, TRACK_W, 0, fill="#D8EFD5", outline=OK, width=2
        )
        # 缝隙中心线
        self.gap_line = c.create_line(0, 0, TRACK_W, 0, fill=OK, dash=(6, 4))

        # 玩家标记
        self.player_item = c.create_oval(0, 0, 0, 0, fill=ACCENT, outline=BORDER, width=2)

        # 顶部信息
        self.track_title = c.create_text(
            12, 14, anchor="nw", text="跟随通道",
            fill=MUTED, font=("Microsoft YaHei UI", 10),
        )

        # 覆盖提示（倒计时 / 未识别 / 结算）
        self.overlay = c.create_text(
            cx, TRACK_H // 2, text="", fill=TEXT,
            font=("Microsoft YaHei UI", 22, "bold"), width=TRACK_W - 40,
            justify="center",
        )

    def _bind_keys(self) -> None:
        self.root.bind("<KeyPress>", self._on_key_press)
        self.root.bind("<KeyRelease>", self._on_key_release)
        self.root.protocol("WM_DELETE_WINDOW", lambda: self._commands.append("quit"))

    def _on_key_press(self, event) -> None:
        key = event.keysym
        self._held.add(key)
        if key == "Escape":
            self._commands.append("quit")
        elif key == "space":
            self._commands.append("confirm")
        elif key.lower() == "r":
            self._commands.append("restart")
        elif key == "F1":
            self._commands.append("toggle_debug")
        elif key == "F2":
            self._commands.append("rotate_camera")

    def _on_key_release(self, event) -> None:
        self._held.discard(event.keysym)

    # ------------------------------------------------------------------
    # View 接口
    # ------------------------------------------------------------------
    def tick(self, fps: int) -> float:
        target = 1.0 / max(1, fps)
        now = time.perf_counter()
        elapsed = now - self._last_time
        if elapsed < target:
            time.sleep(target - elapsed)
            elapsed = target
        self._last_time = time.perf_counter()
        return elapsed

    def poll_events(self) -> List[str]:
        commands, self._commands = self._commands, []
        return commands

    def read_move_keys(self) -> Tuple[bool, bool]:
        return ("Up" in self._held or "w" in self._held,
                "Down" in self._held or "s" in self._held)

    # ------------------------------------------------------------------
    def render(self, snap: GameSnapshot, hud: Dict) -> None:
        try:
            self._update_track(snap)
            self._update_stats(snap, hud)
            self._update_status(hud)
            self._update_overlay(snap, hud)
            self.root.update()
        except tk.TclError:
            self._commands.append("quit")

    # ------------------------------------------------------------------
    def _update_track(self, snap: GameSnapshot) -> None:
        c = self.canvas
        cx = TRACK_W // 2
        s = self._scale

        # 取离玩家最近的那根管道，作为当前目标
        gap_top = gap_bottom = None
        if snap.pipes:
            nearest = min(snap.pipes, key=lambda p: abs(p.screen_x + config.PIPE_W / 2 - snap.bird_x))
            gap_top = nearest.gap_top
            gap_bottom = nearest.gap_bottom

        if gap_top is not None:
            top = max(0, gap_top * s)
            bottom = min(TRACK_H, gap_bottom * s)
            c.coords(self.gap_item, 8, top, TRACK_W - 8, bottom)
            c.coords(self.gap_line, 8, (top + bottom) / 2, TRACK_W - 8, (top + bottom) / 2)
            inside = gap_top <= snap.bird_y <= gap_bottom
            c.itemconfig(self.player_item, fill=OK if inside else BAD)
        else:
            c.itemconfig(self.player_item, fill=ACCENT)

        y = max(12, min(TRACK_H - 12, snap.bird_y * s))
        r = 13
        c.coords(self.player_item, cx - r, y - r, cx + r, y + r)

    def _update_stats(self, snap: GameSnapshot, hud: Dict) -> None:
        self.value_labels["score"].config(text=str(snap.score))
        self.value_labels["pushup"].config(text=str(hud.get("pushup_count", 0)))
        self.value_labels["speed"].config(text=f"{snap.speed:.0f}")
        self.value_labels["amplitude"].config(text=f"{hud.get('amplitude', 0.0):.2f}")

        form_text = hud.get("form_text", "")
        elbow = self.value_labels["elbow"]
        if "键盘模式" in form_text or not form_text:
            elbow.config(text="--", fg=TEXT)
        else:
            elbow.config(text=form_text, fg=OK if hud.get("form_ok", True) else BAD)

    def _update_status(self, hud: Dict) -> None:
        if not hud.get("started", True):
            text, color = "准备中", MUTED
        elif hud.get("countdown", 0) > 0:
            text, color = f"倒计时 {hud['countdown']}", ACCENT
        elif hud.get("can_start", True) is False:
            text, color = "未识别到人", BAD
        else:
            text, color = hud.get("mode", "-"), OK
        self.status.config(text=text, fg=color)

    def _update_overlay(self, snap: GameSnapshot, hud: Dict) -> None:
        if not hud.get("started", True):
            text = "按 空格 开始"
            if not hud.get("can_start", True):
                text = "没检测到你\n请站到摄像头前"
        elif hud.get("countdown", 0) > 0:
            text = f"准备  {hud['countdown']}"
        elif snap.game_over and hud.get("show_panel", True):
            text = f"训练结束\n得分 {snap.score}\n按 R 重新开始"
        else:
            text = ""
        self.canvas.itemconfig(self.overlay, text=text)

    # ------------------------------------------------------------------
    def close(self) -> None:
        try:
            self.root.destroy()
        except tk.TclError:
            pass
