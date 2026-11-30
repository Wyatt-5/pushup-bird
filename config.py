"""项目全局配置。

所有可调参数集中在此，调整游戏表现不需要改动任何模块的实现。
"""
from __future__ import annotations

# ---------------- 屏幕 ----------------
SCREEN_W: int = 960
SCREEN_H: int = 600
FPS: int = 60

# ---------------- 小鸟 ----------------
BIRD_X: int = 180               # 键盘模式下固定的水平位置
BIRD_RADIUS: int = 18           # 碰撞圆半径（略小于贴图，手感更宽容）
BIRD_SPRITE_W: int = 48
BIRD_SPRITE_H: int = 34
BIRD_FOLLOW_RATE: float = 12.0  # 向目标位置靠拢的速率（1/秒）

# ---------------- 波浪通道 ----------------
PIPE_W: int = 72
PIPE_SPACING: int = 320         # 相邻管道的世界坐标间距
WAVE_LENGTH: float = 760.0      # 正弦波一个完整周期对应的世界像素
GAP_HEIGHT: float = 170.0       # 上下管道之间的缝隙高度
TOP_MARGIN: int = 50
BOTTOM_MARGIN: int = 50
GROUND_H: int = 50              # 底部地面高度
FIRST_PIPE_OFFSET: float = 820.0

# 缝隙中心的取值范围，保证管道始终完整显示在屏幕内
GAP_CENTER_MID: float = SCREEN_H / 2
GAP_CENTER_MIN: float = TOP_MARGIN + GAP_HEIGHT / 2
GAP_CENTER_MAX: float = SCREEN_H - BOTTOM_MARGIN - GAP_HEIGHT / 2

# AR 模式下没有地面，缝隙可以使用更大的纵向范围
AR_GAP_MARGIN: int = 8

# ---------------- 速度与难度（随分数递增） ----------------
SCROLL_SPEED_START: float = 170.0
SCROLL_SPEED_MAX: float = 420.0
SCROLL_SPEED_PER_SCORE: float = 9.0

WAVE_AMPLITUDE_START: float = 80.0
WAVE_AMPLITUDE_MAX: float = 140.0
WAVE_AMPLITUDE_PER_SCORE: float = 3.0

# 缝隙中心是否跟随玩家静止时的头部高度。
# False：固定在屏幕中线，玩家需要主动俯身才能跟上，动作幅度更大。
WAVE_CENTER_FOLLOWS_FACE: bool = False

# ---------------- 俯卧撑计数（基于高度信号，自适应阈值） ----------------
PUSHUP_BAND: float = 0.25       # 取当前起伏范围上下各 25% 作为触发带
PUSHUP_MIN_RANGE: float = 0.15  # 起伏范围小于该值视为静止
PUSHUP_WINDOW: float = 3.0      # 统计极值的时间窗口（秒）
PUSHUP_MIN_INTERVAL: float = 0.30

# ---------------- 摄像头 ----------------
# 可通过 tools/camera_check.py 查询本机可用的设备编号
CAMERA_INDEX: int = 0
CAMERA_ROTATION: int = 0  # 顺时针旋转角度：0、90、180、270

# 姿态模型精度：lite（最快）/ full（更准）/ heavy（最准，较慢）
POSE_MODEL: str = "full"
CAMERA_GAIN: float = 1.0        # 小鸟相对眼睛位移的放大倍数（1.0 = 完全贴合）
BIRD_X_MIN: int = 100           # AR 模式下小鸟水平活动范围
BIRD_X_MAX: int = 700

# ---------------- 手肘检测（姿势矫正） ----------------
# 开启后 HUD 显示手肘角度，F1 可查看肩-肘-腕连线。
# 要求手臂完整进入画面，否则会提示"手臂不在画面内"。
ENABLE_ELBOW_FEATURE: bool = True

# ---------------- 音频 ----------------
AUDIO_ENABLED: bool = True
BGM_VOLUME: float = 0.28
SFX_VOLUME: float = 0.70

# ---------------- 语音触发 ----------------
VOICE_ENABLED: bool = True
VOICE_KEYWORD: str = "开始"

# ---------------- 开局倒计时 ----------------
COUNTDOWN_SECONDS: float = 3.0

# ---------------- 死亡动画 ----------------
DEATH_BOUNCE_VY: float = -330.0  # 撞击后向上的初速度（像素/秒）
DEATH_GRAVITY: float = 1900.0
DEATH_SPIN: float = 380.0        # 旋转角速度（度/秒）
DEATH_OFFSCREEN_EXTRA: int = 40  # 完全移出屏幕下方多少像素后结束动画
GAMEOVER_PANEL_DELAY: float = 1.0  # 死亡动画结束后多久弹出结算面板（秒）

# ---------------- 撞击震动 ----------------
# 0 表示关闭。启用后会在撞击瞬间做短暂的画面抖动。
SHAKE_SECONDS: float = 0.0
SHAKE_PIXELS: float = 0.0

# ---------------- 界面 ----------------
SHOW_LANDMARKS: bool = True      # 启动时显示关节点，可用 F1 切换
