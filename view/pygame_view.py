"""Pygame 视图实现。

职责单一：把 GameSnapshot + HUD 画到屏幕上。

视觉风格：Flappy Bird 的暖色调——奶油色圆角卡片 + 深棕描边 + 橙色强调色。
世界画面先画到离屏 surface，再带偏移贴到屏幕，用来做撞击震动（HUD 不抖）。
"""
from __future__ import annotations

import math
import os
from typing import Dict, List, Optional, Tuple

import pygame

import config
from core.game_model import GameSnapshot
from pose.landmarks import POSE_CONNECTIONS
from view.assets import PipeArt, load, make_background, make_bird_frames, make_ground

# ---------------- 配色 ----------------
CARD_FILL = (255, 252, 240, 238)
CARD_BORDER = (124, 92, 58)
TEXT_DARK = (64, 48, 32)
TEXT_MUTED = (128, 108, 88)
ACCENT = (245, 166, 35)
ACCENT_DARK = (200, 130, 20)
SHADOW = (0, 0, 0, 70)
OK_GREEN = (74, 154, 82)
BAD_RED = (198, 92, 84)
TRACK_BG = (245, 241, 231)


class PygameView:
    def __init__(self, title: str = "俯卧撑小鸟 Push-up Bird") -> None:
        pygame.init()
        self.screen = pygame.display.set_mode((config.SCREEN_W, config.SCREEN_H))
        pygame.display.set_caption(title)
        self.clock = pygame.time.Clock()

        self._scene = pygame.Surface((config.SCREEN_W, config.SCREEN_H)).convert()

        self.background = make_background(config.SCREEN_W, config.SCREEN_H)
        self.ground = make_ground(config.SCREEN_W, config.GROUND_H)
        self.bird_frames = make_bird_frames(config.BIRD_SPRITE_W, config.BIRD_SPRITE_H)
        self.pipe_art = PipeArt(config.PIPE_W)

        self._last_bird_y: Optional[float] = None
        self._cam_surface: Optional[pygame.Surface] = None
        self._cam_seq: int = -1
        self._start_button: Optional[pygame.Rect] = None
        self._mode_button: Optional[pygame.Rect] = None
        self.dashboard: bool = False

        self.gameover_img: Optional[pygame.Surface] = None
        try:
            self.gameover_img = pygame.transform.smoothscale(load("gameover.png"), (288, 63))
        except Exception:
            self.gameover_img = None

        self.font_count = self._font(96)
        self.font_huge = self._font(52)
        self.font_big = self._font(40)
        self.font_mid = self._font(26)
        self.font_small = self._font(18)

    # ------------------------------------------------------------------
    _FONT_CANDIDATES = (
        r"C:\Windows\Fonts\msyhbd.ttc",
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        r"C:\Windows\Fonts\Deng.ttf",
    )

    @classmethod
    def _font(cls, size: int) -> pygame.font.Font:
        for path in cls._FONT_CANDIDATES:
            if os.path.exists(path):
                try:
                    return pygame.font.Font(path, size)
                except Exception:
                    continue
        return pygame.font.Font(None, size)

    # ------------------------------------------------------------------
    def tick(self, fps: int) -> float:
        return self.clock.tick(fps) / 1000.0

    def poll_events(self) -> List[str]:
        commands: List[str] = []
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                commands.append("quit")
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    commands.append("quit")
                elif event.key in (pygame.K_SPACE, pygame.K_RETURN):
                    commands.append("confirm")
                elif event.key == pygame.K_r:
                    commands.append("restart")
                elif event.key == pygame.K_F1:
                    commands.append("toggle_debug")
                elif event.key == pygame.K_F2:
                    commands.append("rotate_camera")
                elif event.key == pygame.K_TAB:
                    self.dashboard = not self.dashboard
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if self._start_button is not None and self._start_button.collidepoint(event.pos):
                    commands.append("confirm")
                elif self._mode_button is not None and self._mode_button.collidepoint(event.pos):
                    self.dashboard = not self.dashboard
        return commands

    def read_move_keys(self):
        keys = pygame.key.get_pressed()
        up = keys[pygame.K_UP] or keys[pygame.K_w]
        down = keys[pygame.K_DOWN] or keys[pygame.K_s]
        return bool(up), bool(down)

    # ------------------------------------------------------------------
    # 绘制工具
    # ------------------------------------------------------------------
    def _draw_card(self, rect: pygame.Rect, fill=CARD_FILL, border=CARD_BORDER,
                   radius: int = 16, border_w: int = 3) -> None:
        shadow = pygame.Surface((rect.w, rect.h), pygame.SRCALPHA)
        pygame.draw.rect(shadow, SHADOW, shadow.get_rect(), border_radius=radius)
        self.screen.blit(shadow, (rect.x + 3, rect.y + 4))

        card = pygame.Surface((rect.w, rect.h), pygame.SRCALPHA)
        pygame.draw.rect(card, fill, card.get_rect(), border_radius=radius)
        pygame.draw.rect(card, border, card.get_rect(), border_w, border_radius=radius)
        self.screen.blit(card, rect.topleft)

    def _text(self, text: str, font: pygame.font.Font, center: Tuple[int, int],
              color=TEXT_DARK, bold: bool = False) -> None:
        surf = font.render(text, True, color)
        rect = surf.get_rect(center=center)
        self.screen.blit(surf, rect)
        if bold:
            self.screen.blit(surf, (rect.x + 1, rect.y))

    def _rule(self, x1: int, x2: int, y: int) -> None:
        pygame.draw.line(self.screen, (222, 202, 172), (x1, y), (x2, y), 2)

    # ------------------------------------------------------------------
    # 主渲染
    # ------------------------------------------------------------------
    def render(self, snap: GameSnapshot, hud: Dict) -> None:
        if self.dashboard:
            self._draw_dashboard(snap, hud)
            self._draw_dashboard_overlays(snap, hud)
        else:
            is_ar = hud.get("camera_frame") is not None
            self._draw_world(snap, hud, is_ar)
            self._present_scene(snap)
            self._draw_hud(snap, hud)
            self._draw_overlays(snap, hud)
        pygame.display.flip()

    def _present_scene(self, snap: GameSnapshot) -> None:
        """把世界画面贴到屏幕；撞击时带一点震动偏移。"""
        if snap.shake > 0:
            # 轻微放大后偏移，避免抖动时画面边缘出现空隙
            amp = config.SHAKE_PIXELS * snap.shake
            now = pygame.time.get_ticks()
            zoom = 1.06
            w2 = int(config.SCREEN_W * zoom)
            h2 = int(config.SCREEN_H * zoom)
            scaled = pygame.transform.smoothscale(self._scene, (w2, h2))
            dx = int(math.sin(now * 0.09) * amp) - (w2 - config.SCREEN_W) // 2
            dy = int(math.cos(now * 0.11) * amp * 0.7) - (h2 - config.SCREEN_H) // 2
            self.screen.blit(scaled, (dx, dy))
            return
        self.screen.blit(self._scene, (0, 0))

    # ------------------------------------------------------------------
    # 世界（画到 self._scene）
    # ------------------------------------------------------------------
    def _draw_world(self, snap: GameSnapshot, hud: Dict, is_ar: bool) -> None:
        self._draw_background(hud)
        self._draw_pipes(snap)
        if not is_ar:
            self._scene.blit(self.ground, (0, config.SCREEN_H - config.GROUND_H))
        self._draw_bird(snap)
        if hud.get("debug_eyes"):
            self._draw_landmarks(hud)

    def _draw_background(self, hud: Dict) -> None:
        frame = hud.get("camera_frame")
        if frame is None:
            self._scene.blit(self.background, (0, 0))
            return

        seq = hud.get("camera_frame_seq", 0)
        if seq != self._cam_seq or self._cam_surface is None:
            height, width = frame.shape[:2]
            surface = pygame.image.frombuffer(frame.tobytes(), (width, height), "RGB")
            self._cam_surface = surface.convert()
            self._cam_seq = seq
        self._scene.blit(self._cam_surface, (0, 0))

    def _draw_pipes(self, snap: GameSnapshot) -> None:
        art = self.pipe_art
        for pipe in snap.pipes:
            x = int(round(pipe.screen_x))
            if x > config.SCREEN_W or x + config.PIPE_W < 0:
                continue
            gap_top = int(round(pipe.gap_top))
            gap_bottom = int(round(pipe.gap_bottom))
            if gap_top > 0:
                self._scene.blit(art.surface(gap_top, flip=True), (x, 0))
            bottom_h = config.SCREEN_H - gap_bottom
            if bottom_h > 0:
                self._scene.blit(art.surface(bottom_h, flip=False), (x, gap_bottom))

    def _draw_bird(self, snap: GameSnapshot) -> None:
        if self._last_bird_y is None:
            self._last_bird_y = snap.bird_y
        dy = snap.bird_y - self._last_bird_y
        self._last_bird_y = snap.bird_y

        if dy < -0.8:
            frame = 0
        elif dy > 0.8:
            frame = 2
        else:
            frame = 1

        image = self.bird_frames[frame]
        if abs(snap.bird_angle) > 0.5:
            image = pygame.transform.rotate(image, snap.bird_angle)

        rect = image.get_rect(center=(int(snap.bird_x), int(snap.bird_y)))
        self._scene.blit(image, rect)

    # ------------------------------------------------------------------
    # 关节点
    # ------------------------------------------------------------------
    def _draw_landmarks(self, hud: Dict) -> None:
        self._draw_skeleton(hud.get("pose_points"))
        self._draw_eye_points(hud.get("eye_points"))
        self._draw_arms(hud.get("arm_chains"), hud.get("form_text", ""),
                        hud.get("arm_in_frame", True))

    def _draw_skeleton(self, points) -> None:
        if not points or len(points) < 33:
            return

        layer = pygame.Surface((config.SCREEN_W, config.SCREEN_H), pygame.SRCALPHA)
        line_color = (86, 196, 238, 120)
        dot_color = (226, 248, 255, 200)

        def usable(p) -> bool:
            if not (0.0 <= p[0] <= 1.0 and 0.0 <= p[1] <= 1.0):
                return False
            vis = p[2] if len(p) > 2 else 1.0
            return vis >= 0.3

        def to_screen(p):
            return (int(p[0] * config.SCREEN_W), int(p[1] * config.SCREEN_H))

        for a, b in POSE_CONNECTIONS:
            if a >= len(points) or b >= len(points):
                continue
            pa, pb = points[a], points[b]
            if not (usable(pa) and usable(pb)):
                continue
            pygame.draw.aaline(layer, line_color, to_screen(pa), to_screen(pb))
            pygame.draw.line(layer, (line_color[0], line_color[1], line_color[2], 60),
                             to_screen(pa), to_screen(pb), 2)

        for p in points:
            if not usable(p):
                continue
            pygame.draw.circle(layer, dot_color, to_screen(p), 3)

        self._scene.blit(layer, (0, 0))

    def _draw_eye_points(self, points) -> None:
        if not points:
            return
        for p in points:
            pos = (int(p[0] * config.SCREEN_W), int(p[1] * config.SCREEN_H))
            pygame.draw.circle(self._scene, (255, 96, 96), pos, 6)
            pygame.draw.circle(self._scene, (255, 255, 255), pos, 6, 2)

    def _draw_arms(self, chains, form_text: str = "", in_frame: bool = True) -> None:
        """左右两条手臂都画（在画面内的那几条）。"""
        if not chains:
            return

        drawn = 0
        for chain in chains:
            pts = []
            ok = True
            for p in chain:
                px, py = int(p[0] * config.SCREEN_W), int(p[1] * config.SCREEN_H)
                if not (0 <= px < config.SCREEN_W and 0 <= py < config.SCREEN_H):
                    ok = False
                    break
                pts.append((px, py))
            if not ok:
                continue

            pygame.draw.lines(self._scene, (0, 214, 255), False, pts, 4)
            for i, pos in enumerate(pts):
                color = (0, 255, 140) if i == 1 else (0, 170, 210)
                radius = 8 if i == 1 else 6
                pygame.draw.circle(self._scene, color, pos, radius)
                pygame.draw.circle(self._scene, (255, 255, 255), pos, radius, 2)

            if drawn == 0:
                for name, pos in zip(("肩", "肘", "腕"), pts):
                    label = self.font_small.render(name, True, (255, 255, 255))
                    self._scene.blit(label, (pos[0] + 10, pos[1] + 4))
                if in_frame and form_text:
                    surface = self.font_small.render(form_text, True, (0, 255, 140))
                    self._scene.blit(surface, (pts[1][0] + 12, pts[1][1] - 16))
            drawn += 1

    # ------------------------------------------------------------------
    # HUD 卡片
    # ------------------------------------------------------------------
    def _draw_hud(self, snap: GameSnapshot, hud: Dict) -> None:
        self._draw_score_card(snap)
        self._draw_pushup_card(hud)
        self._draw_form_pill(hud)

    def _draw_score_card(self, snap: GameSnapshot) -> None:
        rect = pygame.Rect(16, 14, 174, 118)
        self._draw_card(rect)
        cx = rect.centerx
        self._text("分 数", self.font_small, (cx, rect.y + 20), TEXT_MUTED)
        self._text(str(snap.score), self.font_huge, (cx, rect.y + 58), TEXT_DARK, bold=True)
        self._rule(rect.x + 22, rect.right - 22, rect.y + 86)
        self._text(f"速度 {snap.speed:0.0f}", self.font_small, (cx, rect.y + 100), TEXT_MUTED)

    def _draw_pushup_card(self, hud: Dict) -> None:
        rect = pygame.Rect(config.SCREEN_W - 190, 14, 174, 118)
        self._draw_card(rect)
        cx = rect.centerx
        self._text("俯 卧 撑", self.font_small, (cx, rect.y + 20), TEXT_MUTED)
        self._text(str(hud.get("pushup_count", 0)), self.font_huge,
                   (cx, rect.y + 58), ACCENT_DARK, bold=True)
        self._rule(rect.x + 22, rect.right - 22, rect.y + 86)
        self._text(f"幅度 {hud.get('amplitude', 0.0):0.2f}", self.font_small,
                   (cx, rect.y + 100), TEXT_MUTED)

    def _draw_form_pill(self, hud: Dict) -> None:
        form_text = hud.get("form_text", "")
        if not form_text:
            return
        ok = hud.get("form_ok", True)
        rect = pygame.Rect(config.SCREEN_W - 190, 140, 174, 34)
        fill = (226, 246, 226, 235) if ok else (255, 228, 226, 235)
        border = (96, 158, 96) if ok else (198, 92, 84)
        self._draw_card(rect, fill=fill, border=border, radius=12, border_w=2)
        self._text(form_text, self.font_small, rect.center,
                   (54, 122, 54) if ok else (176, 54, 46))

    # ------------------------------------------------------------------
    # 覆盖层
    # ------------------------------------------------------------------
    # 专业模式（轨迹预览）
    # ------------------------------------------------------------------
    FIELD = pygame.Rect(48, 88, 864, 356)

    def _draw_dashboard(self, snap: GameSnapshot, hud: Dict) -> None:
        self.screen.fill((247, 244, 236))

        title = self.font_mid.render("专业模式", True, TEXT_DARK)
        self.screen.blit(title, (48, 26))
        hint = self.font_small.render("跟着这条曲线走", True, TEXT_MUTED)
        self.screen.blit(hint, (48 + title.get_width() + 18, 34))

        back = self.font_small.render("返回游戏（Tab）", True, TEXT_MUTED)
        back_rect = back.get_rect()
        back_rect.topright = (config.SCREEN_W - 48, 34)
        self.screen.blit(back, back_rect)
        pygame.draw.line(self.screen, (200, 186, 166),
                         (back_rect.left, back_rect.bottom + 2),
                         (back_rect.right, back_rect.bottom + 2), 1)
        self._mode_button = back_rect.inflate(16, 16)

        pygame.draw.line(self.screen, (214, 202, 180), (48, 68), (config.SCREEN_W - 48, 68), 2)

        self._draw_curve(snap)
        self._draw_stats(snap, hud)

        foot = self.font_small.render("Tab 返回游戏    F1 关节点    ESC 退出", True, TEXT_MUTED)
        foot_rect = foot.get_rect()
        foot_rect.center = (config.SCREEN_W // 2, config.SCREEN_H - 22)
        self.screen.blit(foot, foot_rect)

    # ------------------------------------------------------------------
    def _to_field(self, screen_x: float, screen_y: float):
        field = self.FIELD
        return (
            field.x + int(screen_x * field.w / float(config.SCREEN_W)),
            field.y + int(screen_y * field.h / float(config.SCREEN_H)),
        )

    def _dashed_polyline(self, points, color, width: int = 2,
                         dash: int = 9, gap: int = 7) -> None:
        """沿折线画虚线（pygame 没有现成的虚线折线）。"""
        if len(points) < 2:
            return
        period = dash + gap
        travelled = 0.0

        for index in range(len(points) - 1):
            x0, y0 = points[index]
            x1, y1 = points[index + 1]
            seg = math.hypot(x1 - x0, y1 - y0)
            if seg <= 0:
                continue

            step = 0.0
            while step < seg:
                phase = (travelled + step) % period
                if phase < dash:
                    run = min(dash - phase, seg - step)
                    t0 = step / seg
                    t1 = min(step + run, seg) / seg
                    pygame.draw.line(
                        self.screen, color,
                        (x0 + (x1 - x0) * t0, y0 + (y1 - y0) * t0),
                        (x0 + (x1 - x0) * t1, y0 + (y1 - y0) * t1),
                        width,
                    )
                    step += run
                else:
                    step += min(period - phase, seg - step)

            travelled += seg

    def _target_y_at(self, snap: GameSnapshot, screen_x: float):
        """在轨迹上插值出玩家所在横坐标对应的目标高度。"""
        points = snap.trajectory
        if not points:
            return None
        for k in range(len(points) - 1):
            x0, y0 = points[k]
            x1, y1 = points[k + 1]
            if x0 <= screen_x <= x1:
                if x1 == x0:
                    return y0
                t = (screen_x - x0) / (x1 - x0)
                return y0 + (y1 - y0) * t
        return points[-1][1] if screen_x > points[-1][0] else points[0][1]

    def _draw_motion_guides(self, snap: GameSnapshot) -> None:
        """绘制会向左移动的参照物，让"世界在滚动"看得见。

        1. 每 160 世界像素一条竖向刻度线；
        2. 每根柱子一条竖直标记，标出它的缝隙开口。
        """
        field = self.FIELD

        # 滚动刻度：对齐世界坐标，随 scroll_offset 一起左移
        step = 160
        start = int(snap.scroll_offset // step) * step
        world = start
        while world <= snap.scroll_offset + config.SCREEN_W:
            screen_x = world - snap.scroll_offset
            fx, _ = self._to_field(screen_x, 0)
            if field.x <= fx <= field.right:
                pygame.draw.line(self.screen, (232, 226, 212),
                                 (fx, field.y + 4), (fx, field.bottom - 4), 1)
            world += step

        # 柱子标记：缝隙开口的上下端点
        for pipe in snap.pipes:
            screen_x = pipe.screen_x + config.PIPE_W / 2
            fx, _ = self._to_field(screen_x, 0)
            if not (field.x <= fx <= field.right):
                continue
            _, top = self._to_field(0, pipe.gap_top)
            _, bottom = self._to_field(0, pipe.gap_bottom)
            pygame.draw.line(self.screen, (150, 196, 152),
                             (fx, top), (fx, bottom), 2)
            pygame.draw.line(self.screen, (150, 196, 152), (fx - 6, top), (fx + 6, top), 3)
            pygame.draw.line(self.screen, (150, 196, 152), (fx - 6, bottom), (fx + 6, bottom), 3)

    def _draw_curve(self, snap: GameSnapshot) -> None:
        """把后续柱子的中心点连成一条曲线，玩家跟着它走。"""
        field = self.FIELD

        self._draw_motion_guides(snap)

        points = snap.trajectory
        if not points:
            return

        # 玩家所在竖线
        px, _ = self._to_field(snap.bird_x, 0)

        # 已过去的段落画淡，前方待跟随的段落画实，突出"可预知"的部分
        past, future = [], []
        for sx, sy in points:
            target_list = future if sx >= snap.bird_x else past
            target_list.append(self._to_field(sx, sy))
        if len(past) > 1:
            pygame.draw.lines(self.screen, (206, 200, 186), False, past, 3)
        if len(future) > 1:
            pygame.draw.lines(self.screen, OK_GREEN, False, future, 4)

        # 缝隙的上下边界：碰到即出局，用虚线提示不可触碰的范围
        half = config.GAP_HEIGHT / 2.0
        field = self.FIELD
        for offset in (-half, half):
            edge = []
            for sx, sy in points:
                fx, fy = self._to_field(sx, min(max(sy + offset, 0.0), float(config.SCREEN_H)))
                edge.append((fx, max(field.y, min(field.bottom, fy))))
            self._dashed_polyline(edge, (212, 150, 138), width=2, dash=9, gap=7)
        for y in range(field.y + 6, field.bottom - 6, 18):
            pygame.draw.line(self.screen, (214, 206, 190), (px, y), (px, y + 9), 1)

        target = self._target_y_at(snap, snap.bird_x)
        _, ty = self._to_field(0, target if target is not None else snap.bird_y)
        _, by = self._to_field(0, snap.bird_y)

        inside = target is not None and abs(snap.bird_y - target) <= config.GAP_HEIGHT / 2
        color = OK_GREEN if inside else BAD_RED

        # 目标点在曲线上的位置，以及与玩家的连线（直观显示偏差）
        if target is not None:
            pygame.draw.line(self.screen, (170, 200, 172), (px, ty), (px, by), 2)
            pygame.draw.circle(self.screen, OK_GREEN, (px, ty), 5)
        # 玩家标记
        pygame.draw.circle(self.screen, color, (px, by), 12)
        pygame.draw.circle(self.screen, (255, 255, 255), (px, by), 12, 3)

    # ------------------------------------------------------------------
    def _draw_stats(self, snap: GameSnapshot, hud: Dict) -> None:
        """底部数值区：横向排列，只用竖线分隔。"""
        top = 470
        pygame.draw.line(self.screen, (214, 202, 180), (48, top), (config.SCREEN_W - 48, top), 2)

        entries = [
            ("分数", str(snap.score), ACCENT_DARK, True),
            ("俯卧撑", str(hud.get("pushup_count", 0)), ACCENT_DARK, True),
            ("速度", f"{snap.speed:.0f}", TEXT_DARK, False),
            ("幅度", f"{hud.get('amplitude', 0.0):.2f}", TEXT_DARK, False),
            ("手肘", hud.get("form_text") or "--", TEXT_DARK, False),
        ]

        width = (config.SCREEN_W - 96) / len(entries)
        for index, (label, value, color, big) in enumerate(entries):
            cx = int(48 + width * (index + 0.5))

            if "键盘模式" in value:
                value, color = "--", TEXT_DARK
            if label == "手肘" and value != "--":
                color = OK_GREEN if hud.get("form_ok", True) else BAD_RED

            self._text(label, self.font_small, (cx, top + 22), TEXT_MUTED)
            self._text(value, self.font_big if big else self.font_mid,
                       (cx, top + 62), color, bold=big)

            if index:
                x = int(48 + width * index)
                pygame.draw.line(self.screen, (226, 216, 198), (x, top + 10), (x, top + 98), 1)

    def _draw_dashboard_overlays(self, snap: GameSnapshot, hud: Dict) -> None:
        if not hud.get("started", True):
            text = "按 空格 开始" if hud.get("can_start", True) else "没检测到你，请站到摄像头前"
            color = TEXT_DARK if hud.get("can_start", True) else BAD_RED
            self._text(text, self.font_mid, (config.SCREEN_W // 2, 560), color)
            return

        if hud.get("countdown", 0) > 0:
            self._text(str(hud["countdown"]), self.font_count,
                       (config.SCREEN_W // 2, 266), ACCENT_DARK, bold=True)
            return

        if snap.game_over and hud.get("show_panel", True):
            self._draw_gameover(snap)

    # ------------------------------------------------------------------
    def _draw_overlays(self, snap: GameSnapshot, hud: Dict) -> None:
        if not hud.get("started", True):
            self._draw_ready_menu(hud)
            return

        self._start_button = None

        if hud.get("countdown", 0) > 0:
            self._draw_countdown(hud)
            return

        if snap.game_over and hud.get("show_panel", True):
            self._draw_gameover(snap)

    def _draw_ready_menu(self, hud: Dict) -> None:
        self._start_button = None
        can_start = hud.get("can_start", True)

        panel = pygame.Rect(0, 0, 560, 404)
        panel.center = (config.SCREEN_W // 2, config.SCREEN_H // 2 - 8)
        self._draw_card(panel, fill=(255, 252, 240, 242))
        cx = panel.centerx

        self._text("俯卧撑小鸟", self.font_big, (cx, panel.y + 50), TEXT_DARK, bold=True)
        self._text("PUSH-UP BIRD", self.font_small, (cx, panel.y + 86), TEXT_MUTED)
        self._rule(panel.x + 40, panel.right - 40, panel.y + 110)

        if can_start:
            button = pygame.Rect(0, 0, 300, 64)
            button.center = (cx, panel.y + 148)
            hovered = button.collidepoint(pygame.mouse.get_pos())
            self._draw_card(
                button,
                fill=(255, 216, 96, 255) if hovered else (255, 230, 142, 255),
                border=ACCENT_DARK, radius=18, border_w=3,
            )
            self._text("开 始 游 戏", self.font_mid, button.center, TEXT_DARK, bold=True)
            self._start_button = button
            self._text("空格 或 对麦克风说「开始」", self.font_small,
                       (cx, panel.y + 196), TEXT_MUTED)

        else:
            self._text("没检测到你", self.font_mid, (cx, panel.y + 150), (198, 60, 52),
                       bold=True)
            self._text("请站到摄像头前，让头、肩膀、手臂都进画面",
                       self.font_small, (cx, panel.y + 186), TEXT_MUTED)
            self._text("识别到之后按 空格 开始", self.font_small,
                       (cx, panel.y + 212), TEXT_MUTED)

        # 专业模式切换按钮
        mode_btn = pygame.Rect(0, 0, 300, 46)
        mode_btn.center = (cx, panel.y + 244)
        mode_hover = mode_btn.collidepoint(pygame.mouse.get_pos())
        self._draw_card(
            mode_btn,
            fill=(240, 232, 214, 255) if mode_hover else (250, 244, 230, 255),
            border=(150, 120, 86), radius=14, border_w=2,
        )
        self._text("专 业 模 式", self.font_mid,
                   mode_btn.center, (120, 92, 60), bold=True)
        self._mode_button = mode_btn

        voice = hud.get("voice_status", "")
        if voice:
            self._text(f"语音：{voice}", self.font_small, (cx, panel.y + 288), (120, 140, 120))

        self._rule(panel.x + 40, panel.right - 40, panel.y + 314)
        self._text("Tab 切换专业模式    F1 关节点    ESC 退出", self.font_small,
                   (cx, panel.y + 340), TEXT_MUTED)
        if hud.get("mode", "").startswith("摄像头"):
            self._text("F2 旋转摄像头 90°", self.font_small,
                       (cx, panel.y + 370), TEXT_MUTED)

    def _draw_countdown(self, hud: Dict) -> None:
        panel = pygame.Rect(0, 0, 220, 220)
        panel.center = (config.SCREEN_W // 2, config.SCREEN_H // 2 - 10)
        self._draw_card(panel)

        cx = panel.centerx
        self._text("准 备", self.font_small, (cx, panel.y + 30), TEXT_MUTED)
        self._text(str(hud.get("countdown", 3)), self.font_count,
                   (cx, panel.y + 108), ACCENT_DARK, bold=True)
        self._text("调整姿势，跟住缝隙", self.font_small,
                   (cx, panel.y + 176), TEXT_MUTED)

    def _draw_gameover(self, snap: GameSnapshot) -> None:
        if self.gameover_img is not None:
            rect = self.gameover_img.get_rect(
                center=(config.SCREEN_W // 2, config.SCREEN_H // 2 - 150)
            )
            self.screen.blit(self.gameover_img, rect)

        card = pygame.Rect(0, 0, 380, 132)
        card.center = (config.SCREEN_W // 2, config.SCREEN_H // 2 + 20)
        self._draw_card(card)
        cx = card.centerx

        self._text("本 局 得 分", self.font_small, (cx, card.y + 24), TEXT_MUTED)
        self._text(str(snap.score), self.font_big, (cx, card.y + 66), ACCENT_DARK, bold=True)
        self._rule(card.x + 30, card.right - 30, card.y + 96)
        self._text("按 R 或 空格 重新开始", self.font_small, (cx, card.y + 112), TEXT_MUTED)

    # ------------------------------------------------------------------
    def close(self) -> None:
        pygame.quit()
