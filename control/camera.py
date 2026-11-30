"""摄像头控制源（MediaPipe Tasks API / Pose Landmarker）。

产出三类数据：
  * 摄像头画面      -> View 作为背景
  * 眼睛坐标        -> 小鸟位置
  * 肩/肘/腕夹角    -> 手肘角度与俯卧撑计数

实现要点：
  1. 模型通过 model_asset_buffer 加载，避免 MediaPipe 的 C++ 层无法处理
     含中文的文件路径。
  2. 取帧与推理在后台线程完成，主循环只读取最新结果，
     避免摄像头 30fps 阻塞渲染。
  3. 画面先裁剪为与窗口一致的宽高比再检测，保证关键点与背景对齐。
"""
from __future__ import annotations

import math
import os
import threading
import time
from typing import Optional, Sequence

import config
from control.base import ControlSource, ControlState
from core.signal import ExpSmoother, PushupCounter, clamp
from pose.posture import ElbowFormAnalyzer, angle_at, angle_at_3d

# 可选的姿态模型：精度越高越慢
MODEL_FILES = {
    "lite": "pose_landmarker_lite.task",
    "full": "pose_landmarker_full.task",
    "heavy": "pose_landmarker_heavy.task",
}
MODELS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "models"
)


def resolve_model_path() -> str:
    """按 config.POSE_MODEL 选择模型，缺失时回退到 lite。"""
    want = getattr(config, "POSE_MODEL", "full")
    path = os.path.join(MODELS_DIR, MODEL_FILES.get(want, MODEL_FILES["lite"]))
    if os.path.exists(path):
        return path
    return os.path.join(MODELS_DIR, MODEL_FILES["lite"])


MODEL_PATH = resolve_model_path()


class CameraControlSource(ControlSource):
    mode = "摄像头"

    # Pose 关键点索引（MediaPipe Pose 标准 33 点）
    EYE_IDS = (1, 2, 3, 4, 5, 6)      # 双眼内眼角/眼中/外眼角
    LEFT_ARM = (11, 13, 15)           # 左肩 / 左肘 / 左腕
    RIGHT_ARM = (12, 14, 16)          # 右肩 / 右肘 / 右腕

    def __init__(
        self,
        camera_index: int = 0,
        smooth_alpha: float = 0.45,
        mirror: bool = True,
        min_visibility: float = 0.5,
        process_height: int = 480,
        detect_interval: int = 2,
        gain: float = 1.0,
        up_angle: float = 150.0,
        down_angle: float = 95.0,
        min_arm_span: float = 0.12,
        max_angle_jump: float = 40.0,
        rotation: int = 0,
    ) -> None:
        if rotation not in (0, 90, 180, 270):
            raise ValueError("rotation must be 0, 90, 180 or 270")
        self.camera_index = camera_index
        self._requested_rotation = rotation
        self._frame_rotation = rotation
        self.mirror = mirror
        self.min_visibility = min_visibility
        self.min_arm_span = min_arm_span
        self.max_angle_jump = max_angle_jump
        self.process_height = process_height
        self.detect_interval = max(1, int(detect_interval))
        self.gain = gain

        self.backend_name = "?"

        self._smooth_x = ExpSmoother(alpha=smooth_alpha)
        self._smooth_y = ExpSmoother(alpha=smooth_alpha)
        self._smooth_angle = ExpSmoother(alpha=0.35)
        self._active_side = 0

        # 手肘（姿势矫正）—— 受视场角限制，默认由 config 关掉
        self._elbow_enabled = bool(getattr(config, "ENABLE_ELBOW_FEATURE", False))
        self._elbow = ElbowFormAnalyzer(down_angle=down_angle, up_angle=up_angle)

        # 不看手肘时，用眼睛高度的起伏来数俯卧撑（和键盘模式同一套算法）
        self._height_counter = PushupCounter(
            band=getattr(config, "PUSHUP_BAND", 0.25),
            min_range=getattr(config, "PUSHUP_MIN_RANGE", 0.15),
            window=getattr(config, "PUSHUP_WINDOW", 3.0),
            min_interval=getattr(config, "PUSHUP_MIN_INTERVAL", 0.30),
        )

        self._cv2 = None
        self._mp = None
        self._landmarker = None
        self._cap = None

        self._pointer_x: float = 0.5
        self._pointer_y: float = 0.5
        self._wave_center_y: Optional[float] = None
        self._eye_points = []
        self._arm_chains = []
        self._pose_points = []
        self._arm_in_frame: bool = False
        self._height: float = 0.5
        self._baseline_y: Optional[float] = None
        self._elbow_angle: Optional[float] = None
        self._pose_seen: bool = False

        self._frame_index: int = 0
        self._timestamp_ms: int = 0
        self.stats = {"detect": 0, "dropped": 0, "side_switch": 0}
        self._last_detect_at: float = 0.0

        # 背景帧
        self._frame_rgb = None
        self._frame_seq: int = 0

        self._lock = threading.Lock()
        self._latest = ControlState(mode=self.mode)
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()

    # ------------------------------------------------------------------
    # 生命周期
    # ------------------------------------------------------------------
    def start(self) -> None:
        try:
            import cv2
            import mediapipe as mp
            from mediapipe.tasks.python import BaseOptions, vision
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "摄像头模式需要 opencv-python 与 mediapipe，请先运行："
                "pip install -r requirements.txt"
            ) from exc

        if not os.path.exists(MODEL_PATH):
            raise RuntimeError(
                f"找不到姿态模型文件：{MODEL_PATH}\n"
                "请确认 assets/models/pose_landmarker_lite.task 存在。"
            )

        self._cv2 = cv2
        self._mp = mp

        with open(MODEL_PATH, "rb") as fp:
            model_bytes = fp.read()

        options = vision.PoseLandmarkerOptions(
            base_options=BaseOptions(model_asset_buffer=model_bytes),
            running_mode=vision.RunningMode.VIDEO,
            num_poses=1,
            min_pose_detection_confidence=0.5,
            min_pose_presence_confidence=0.5,
            min_tracking_confidence=0.5,
        )
        self._landmarker = vision.PoseLandmarker.create_from_options(options)

        self._cap = self._open_camera(cv2)
        if self._cap is None:
            raise RuntimeError(
                f"无法打开摄像头（index={self.camera_index}），"
                "可用 python tools/camera_check.py 查询正确的设备编号。"
            )

        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="camera-worker", daemon=True)
        self._thread.start()

    # ------------------------------------------------------------------
    def _open_camera(self, cv2):
        """依次尝试不同后端，返回第一个能读到"非全黑"画面的设备。"""
        candidates = (
            (self.camera_index, cv2.CAP_DSHOW),
            (self.camera_index, cv2.CAP_ANY),
        )
        for index, backend in candidates:
            cap = cv2.VideoCapture(index, backend)
            if not cap.isOpened():
                cap.release()
                continue

            # 部分设备需要 1~2 秒才输出第一帧有效画面
            deadline = time.time() + 2.5
            while time.time() < deadline:
                ok, frame = cap.read()
                if ok and frame is not None and float(frame.mean()) > 1.0:
                    self.backend_name = "DSHOW" if backend == cv2.CAP_DSHOW else "ANY"
                    return cap
                time.sleep(0.01)
            cap.release()
        return None

    # ------------------------------------------------------------------
    # 后台线程
    # ------------------------------------------------------------------
    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self._tick()
            except Exception:
                time.sleep(0.01)

    def _tick(self) -> None:
        ok, frame = self._cap.read()
        if not ok or frame is None:
            time.sleep(0.005)
            return

        cv2 = self._cv2
        with self._lock:
            rotation = self._requested_rotation
            rotation_changed = rotation != self._frame_rotation
        if rotation_changed:
            self.reset()
            self._pose_seen = False
            self._eye_points = []
            self._wave_center_y = None

        rotation_codes = {
            90: cv2.ROTATE_90_CLOCKWISE,
            180: cv2.ROTATE_180,
            270: cv2.ROTATE_90_COUNTERCLOCKWISE,
        }
        if rotation:
            frame = cv2.rotate(frame, rotation_codes[rotation])
        if self.mirror:
            frame = cv2.flip(frame, 1)

        # 竖幅画面加侧边留白，以免裁掉头或手臂。
        h, w = frame.shape[:2]
        if rotation in (90, 270) and h > w:
            padding = max(0, round(h * config.SCREEN_W / config.SCREEN_H) - w)
            frame = cv2.copyMakeBorder(frame, 0, 0, padding // 2, padding - padding // 2,
                                       cv2.BORDER_CONSTANT)
        else:
            frame = self._crop_to_window(frame)

        self._frame_index += 1
        if not rotation_changed and self._frame_index % self.detect_interval != 0:
            with self._lock:
                self._update_background(frame)
            return

        image = self._to_mediapipe_image(frame)
        if image is None:
            return

        now = time.perf_counter()
        elapsed = 0.0 if self._last_detect_at == 0.0 else now - self._last_detect_at
        self._last_detect_at = now

        self._timestamp_ms += max(1, int(elapsed * 1000)) or 33
        result = self._landmarker.detect_for_video(image, self._timestamp_ms)
        self.stats["detect"] += 1

        poses = getattr(result, "pose_landmarks", None)
        if not poses:
            self._pose_seen = False
        else:
            self._pose_seen = True
            pose = poses[0]
            self._pose_points = [
                (lm.x, lm.y, float(getattr(lm, "visibility", 1.0))) for lm in pose
            ]
            step_dt = max(elapsed, 1 / 60.0)
            world_poses = getattr(result, "pose_world_landmarks", None)
            world = world_poses[0] if world_poses else None

            self._update_position(pose, frame.shape[1], frame.shape[0], step_dt)
            self._update_elbow(pose, world, frame.shape[1], frame.shape[0], step_dt)

        with self._lock:
            self._update_background(frame)
            self._latest = self._state()
            self._frame_rotation = rotation

    # ------------------------------------------------------------------
    def _crop_to_window(self, frame):
        """把画面中心裁剪成和游戏窗口相同的宽高比，避免拉伸变形。"""
        h, w = frame.shape[:2]
        target_ar = config.SCREEN_W / float(config.SCREEN_H)
        src_ar = w / float(h)
        if src_ar > target_ar:
            new_w = max(1, int(h * target_ar))
            x0 = (w - new_w) // 2
            return frame[:, x0:x0 + new_w]
        if src_ar < target_ar:
            new_h = max(1, int(w / target_ar))
            y0 = (h - new_h) // 2
            return frame[y0:y0 + new_h, :]
        return frame

    def _update_background(self, frame) -> None:
        """把画面等比缩放到窗口大小。不做任何平移/拉伸，避免边缘被拉花。"""
        cv2 = self._cv2
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        rgb = cv2.resize(rgb, (config.SCREEN_W, config.SCREEN_H), interpolation=cv2.INTER_LINEAR)
        self._frame_rgb = rgb
        self._frame_seq += 1

    def _to_mediapipe_image(self, frame):
        cv2 = self._cv2
        h, w = frame.shape[:2]
        if h > self.process_height:
            scale = self.process_height / float(h)
            small = cv2.resize(frame, (max(1, int(w * scale)), self.process_height))
        else:
            small = frame
        rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
        return self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb.copy())

    # ------------------------------------------------------------------
    def _update_position(self, pose: Sequence, w: int, h: int, dt: float = 1 / 30.0) -> None:
        try:
            xs = [pose[i].x for i in self.EYE_IDS]
            ys = [pose[i].y for i in self.EYE_IDS]
        except IndexError:
            return

        # 平滑，去掉眼睛关键点的抖动
        eye_x = clamp(self._smooth_x.update(sum(xs) / len(xs)), 0.0, 1.0)
        eye_y = clamp(self._smooth_y.update(sum(ys) / len(ys)), 0.0, 1.0)

        # 水平：眼睛在画面里的横向位置
        self._pointer_x = eye_x

        # 垂直：直接给归一化坐标，小鸟就贴着眼睛，不做任何夹紧
        if self.gain != 1.0:
            eye_y = clamp(0.5 + self.gain * (eye_y - 0.5), 0.0, 1.0)
        self._pointer_y = eye_y

        # 缓慢跟踪头部静止高度，供"缝隙中心跟随头部"模式使用
        if self._baseline_y is None:
            self._baseline_y = eye_y
        else:
            self._baseline_y += 0.01 * (eye_y - self._baseline_y)

        # 缝隙中心：True 时跟随头部高度，False 时固定在屏幕中线
        if getattr(config, "WAVE_CENTER_FOLLOWS_FACE", False):
            self._wave_center_y = self._baseline_y * config.SCREEN_H
        else:
            self._wave_center_y = None

        # 供 View 绘制眼睛关节点
        self._eye_points = list(zip(xs, ys))

        # 关闭手肘检测时，才退化为按头部升降轨迹计数
        if not self._elbow_enabled:
            self._height_counter.update(eye_y, dt)

    def _update_elbow(self, pose: Sequence, world, w: int, h: int, dt: float) -> None:
        """计算手肘夹角。

        可靠性措施（按顺序生效）：
          1. 三个关键点必须都在画面内；
          2. 手臂在画面里的跨度要够大，太远的手臂不采信；
          3. 优先使用 world landmarks 的 3D 坐标，减少透视误差；
          4. 相邻两帧跳变超过阈值视为误检，直接丢弃；
          5. 输出前做指数平滑，并保持侧别稳定，避免左右手来回跳。
        """
        if not self._elbow_enabled:
            self._arm_chains = []
            return

        def inside(x: float, y: float) -> bool:
            return -0.02 <= x <= 1.02 and -0.02 <= y <= 1.02

        sides = (self.LEFT_ARM, self.RIGHT_ARM)
        chains = []
        candidates = []

        for index, ids in enumerate(sides):
            pts = [(pose[i].x, pose[i].y) for i in ids]
            vis = sum(getattr(pose[i], "visibility", 1.0) for i in ids) / 3.0
            if not all(inside(x, y) for x, y in pts):
                continue

            chains.append(pts)
            span = math.hypot(pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]) + math.hypot(
                pts[2][0] - pts[1][0], pts[2][1] - pts[1][1]
            )
            if span >= self.min_arm_span and vis >= self.min_visibility:
                candidates.append((vis, index, pts))

        self._arm_chains = chains

        if not candidates:
            self._arm_in_frame = False
            self._elbow_angle = None
            return

        # 侧别滞回：除非另一侧明显更清晰，否则沿用上一次的手臂
        candidates.sort(key=lambda c: c[0], reverse=True)
        best_vis, best_index, best_pts = candidates[0]
        same_side = next((c for c in candidates if c[1] == self._active_side), None)
        if same_side is not None and best_vis - same_side[0] < 0.15:
            best_vis, best_index, best_pts = same_side
        if best_index != self._active_side:
            self.stats["side_switch"] += 1
        self._active_side = best_index

        self._arm_in_frame = True

        angle = None
        if world is not None:
            ids = sides[best_index]
            try:
                a = (world[ids[0]].x, world[ids[0]].y, world[ids[0]].z)
                b = (world[ids[1]].x, world[ids[1]].y, world[ids[1]].z)
                c = (world[ids[2]].x, world[ids[2]].y, world[ids[2]].z)
                angle = angle_at_3d(a, b, c)
            except Exception:
                angle = None

        if angle is None:
            (sh_x, sh_y), (el_x, el_y), (wr_x, wr_y) = best_pts
            aspect = w / max(1, h)
            angle = angle_at(
                (sh_x * aspect, sh_y),
                (el_x * aspect, el_y),
                (wr_x * aspect, wr_y),
            )

        # 跳变过大说明这一帧识别错了，丢弃
        if self._elbow_angle is not None and abs(angle - self._elbow_angle) > self.max_angle_jump:
            self.stats["dropped"] += 1
            return

        smoothed = self._smooth_angle.update(angle)
        self._elbow_angle = smoothed
        self._elbow.update(smoothed, dt)

    # ------------------------------------------------------------------
    def step(self, dt: float, *, up: bool = False, down: bool = False) -> ControlState:
        """非阻塞：直接返回后台线程算好的最新结果。"""
        with self._lock:
            if self._requested_rotation != self._frame_rotation:
                return ControlState(mode=self.mode, pose_visible=False)
            state = self._latest
            if self._frame_rgb is not None:
                state.camera_frame = self._frame_rgb
                state.camera_frame_seq = self._frame_seq
        state.mode = self.mode
        return state

    def rotate_camera(self) -> bool:
        with self._lock:
            self._requested_rotation = (self._requested_rotation + 90) % 360
        return True

    def _state(self) -> ControlState:
        if self._elbow_enabled:
            count = self._elbow.count
            form_ok = self._elbow.form_ok
        else:
            count = self._height_counter.count
            form_ok = None

        return ControlState(
            target_height=self._height,
            pushup_count=count,
            amplitude=self._height_counter.amplitude,
            elbow_angle=self._elbow_angle if self._elbow_enabled else None,
            form_ok=form_ok,
            pose_visible=self._pose_seen,
            pointer_x=self._pointer_x,
            pointer_y=self._pointer_y,
            wave_center_y=self._wave_center_y,
            eye_points=self._eye_points,
            pose_points=self._pose_points,
            arm_chains=self._arm_chains if self._elbow_enabled else [],
            arm_in_frame=self._arm_in_frame if self._elbow_enabled else None,
            camera_frame=self._frame_rgb,
            camera_frame_seq=self._frame_seq,
            mode=self.mode,
        )

    def reset(self) -> None:
        self._elbow.reset()
        self._height_counter.reset()
        self._smooth_x.reset()
        self._smooth_y.reset()
        self._smooth_angle.reset()
        self._active_side = 0
        self._height = 0.5
        self._pointer_x = 0.5
        self._elbow_angle = None
        self._baseline_y = None
        self._pointer_y = 0.5
        self._arm_chains = []
        self._pose_points = []
        self._arm_in_frame = False

    def close(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
        if self._cap is not None:
            self._cap.release()
            self._cap = None
        if self._landmarker is not None:
            try:
                self._landmarker.close()
            except Exception:
                pass
            self._landmarker = None
