# 俯卧撑小鸟 Push-up Bird

一个用**身体姿势**控制的横版小游戏：小鸟的高度实时跟随你的身体高度，
你需要像做俯卧撑一样**上下起伏**，跟着会摆动的波浪通道穿过柱子。

课程项目：ISI3003A Python 开发实训 | 汕头大学 数学与计算机学院 计算机系

---

## 1. 玩法

- 屏幕上的柱子通道会**上下摆动**（固定正弦波）；
- 小鸟的垂直位置 = 你身体（眼睛/头部）的高度；
- 你趴下去，小鸟下降；你撑起来，小鸟上升；
- 跟住波浪通道就得分，撞到柱子或上下边界就结束；
- 速度与波浪幅度会随分数**自动递增**。

摄像头模式下是 **AR 式** 玩法：摄像头画面直接当背景，
小鸟就贴在你的眼睛上，你抬头低头、左右挪动，小鸟跟着走。

| 操作 | 键盘模式（默认，无需摄像头） | 摄像头模式 |
|---|---|---|
| 上升 | 上箭头 或 W（按住） | 撑起身体 |
| 下降 | 下箭头 或 S（按住） | 趴下身体 |
| 开始 | 空格 / 鼠标点「开始游戏」/ 说「开始」 | 同左 |
| 重开 | R 或 空格（回到准备界面，再按空格开始） | 同左 |
| 开局倒计时 | 按开始后有 3 秒调整姿势 | 同左 |
| 语音开始 | 对麦克风说「开始」 | 同左 |
| 显示/隐藏识别点 | F1（红点=眼睛，青线=肩肘腕） | F1 |
| 旋转摄像头 | — | 准备界面按 F2，每次顺时针转 90° |
| 退出 | ESC | ESC |

---

## 2. 运行

```bash
# 1) 安装依赖
pip install -r requirements.txt

# 2) 键盘模式（推荐先跑这个）
python main.py

# 3) 摄像头体感模式（本机摄像头是 0 号 XiaoMi WebCam）
python main.py --control camera

# 4) 摄像头自检：确认能出画面、能识别到人
python tools/camera_check.py --pose

# 5) 无界面自检（只跑游戏逻辑）
python main.py --selftest --frames 3600

# 6) 无界面冒烟测试（控制 -> 模型 -> 渲染 整条链路）
python tests/smoke_test.py
```

---

## 3. 摄像头模式说明

摄像头横放、竖放或倒放时，在准备界面按 **F2** 调整画面方向。
也可以启动时传入 `--camera-rotation 90`（支持 0、90、180、270），
或修改 `config.py` 的 `CAMERA_ROTATION` 设置默认角度。
旋转会同时应用于摄像头背景和姿态识别，竖幅画面会保留两侧留白。

### 3.1 摄像头编号

设备编号与 `--camera-index` 参数一致，写入 `config.py` 的 `CAMERA_INDEX`。
不同机器编号可能不同，用下面的命令确认：

```bash
python tools/camera_check.py --show
```

会依次打开每个设备并弹窗预览；把画面正确的那个编号填进配置即可。
装上 `pygrabber` 还能直接看到设备名：

想看设备名可以装一下 pygrabber：

```bash
pip install pygrabber
python tools/camera_check.py
```

### 3.2 识别方式

用 MediaPipe 的 **Pose Landmarker**（单模型）同时拿到两类关键点：

| 指标 | 关键点索引 | 用途 |
|---|---|---|
| 双眼内/外眼角 | 1,2,3,4,5,6 | 眼睛 Y 坐标 -> 小鸟高度 |
| 肩 / 肘 / 腕 | 11,13,15 和 12,14,16 | 手肘夹角 -> 俯卧撑计数 / 姿势矫正 |

这是一个 **AR 式** 的叠加：

- 摄像头画面（镜像 + 等比裁成窗口比例）直接铺满背景，**不做任何平移/拉伸**；
- 小鸟的屏幕位置 = 你眼睛在画面里的位置（横向纵向都是），就贴在脸上；
- 碰撞判定用的也是这个坐标，所以**看到哪就是哪**，不会"看着躲过了却撞了"；
- AR 模式下不判上下边界、也不画地面，只有撞柱子才算死；
- 波浪缝隙的中心会对准"你静止时脸的高度"，所以不管摄像头怎么摆，
  缝隙都出现在你脸附近，不会出现"缝隙在头顶、人却在画面底部"；
- 小鸟水平位置夹在 100~700 之间，防止它跑到最右边被突然冒出的柱子撞到。

这不是眼动追踪，只是把眼睛坐标当"指针"用。

### 3.2.1 识别不到会怎样

- **没检测到人**：不让你按空格开始，画面提示"没检测到你"；
### 3.2.1.1 姿态模型精度

`config.py` 的 `POSE_MODEL` 可选 `lite` / `full` / `heavy`，默认 **full**：

| 模型 | 大小 | 实测推理耗时 | 说明 |
|---|---|---|---|
| lite | 5.5 MB | 19.0 ms/帧 | 最轻量，关节点较粗 |
| **full** | 9.0 MB | 31.0 ms/帧 | 默认，精度明显更好 |
| heavy | 29 MB | 更慢 | 需要时再换 |

取帧与推理在后台线程执行，所以 31 ms 的推理不会拖慢 60fps 的画面。

### 3.2.2 手肘检测

`pose/posture.py` 用 **肩(11) - 肘(13) - 腕(15)** 三个关节点算手肘夹角
（优先使用 world landmarks 的三维坐标，减少透视误差）
（余弦定理），再用 `<95°` / `>150°` 两个阈值判定"到位 / 不到位"，
并统计俯卧撑次数。开关在 `config.py`：

```python
ENABLE_ELBOW_FEATURE = True    # 关掉后改用眼睛高度起伏计数
```

为保证可靠性，这里做了四道防线：

1. 三个关键点必须都在画面内，否则不输出角度；
2. 手臂在画面中的跨度要超过阈值，太远的手臂不采信；
3. 相邻两帧跳变超过 40° 视为误检，直接丢弃；
4. 输出前做指数平滑，并对左右手做侧别滞回，避免来回跳。

⚠️ 即使这样，**只有头和肩膀入镜时依然无法测量**，此时 HUD 会提示
「手臂不在画面内」而不会输出假角度。

**俯卧撑次数不受这些影响**：计数基于头部升降轨迹（`core/signal.py` 的
`PushupCounter`），只要头在画面里就能统计。

### 3.2.3 关节点可视化（看它是怎么识别的）

启动时默认显示，随时可以按 **F1** 开关（`config.py` 的 `SHOW_LANDMARKS`）：

| 画面上的东西 | 含义 |
|---|---|
| 青色细线 + 小圆点 | MediaPipe Pose 全部 **33 个关节点 + 35 条连线** |
| 红色圆点 | 用来定位小鸟的 **6 个眼睛关键点**（索引 1~6） |
| 青色粗线 + 肩/肘/腕 标签 | 左右两条手臂都会画，越清晰的那条用来算夹角 |

如果手臂三个点跑出画面，那三根线就**不再绘制**（画出来也是贴边的假线），
同时 HUD 提示「手肘：手臂不在画面内」。

节点的定义（索引、中文名、连接表）都在 `pose/landmarks.py`，
View 画骨架时不需要 import mediapipe。

### 3.3 实现中的三个关键问题

1. **mediapipe 1.x 删掉了 `mp.solutions`**
   旧教程里的 `mp.solutions.holistic` 已经不可用，本项目改用 Tasks API。

2. **中文路径打不开模型**
   MediaPipe 的 C++ 层无法打开含中文的路径（本项目正好在"大三上"目录下）。
   解决办法是先由 Python 读成 bytes，再用 `model_asset_buffer` 传入。

3. **Windows 默认后端返回全黑帧**
   OpenCV 默认走 MSMF 后端，某些驱动一直返回全黑画面。
   现在会优先尝试 DirectShow（CAP_DSHOW），并预留约 2.5 秒预热时间。

### 3.4 为什么游戏不会卡

摄像头本身只有 30fps，`read()` 会阻塞约 33ms。如果放在游戏主循环里，
整个游戏会被拖到 30fps。所以**读帧 + 模型推理放在后台线程**，
主循环只取最新结果：实测从 33ms/帧 降到 0.6ms/帧。

HUD 右上角会显示 `摄像头·已识别` / `摄像头·未识别`，用于确认机位。

---

## 4. 项目结构（MVP 架构）

```
pushup_bird/
├── main.py                      程序入口 / 自检 / 摄像头自检
├── config.py                    全部可调参数（改这里不改代码结构）
├── assets/
│   ├── sprites/                 Flappy Bird 贴图
│   └── models/                  pose_landmarker_lite.task（约 5.5MB）
├── core/                        Model 模型层（纯逻辑，不 import pygame）
│   ├── entities.py              数据实体 Bird / Pipe
│   ├── game_model.py            游戏规则、正弦波浪、碰撞、计分、难度
│   └── signal.py                平滑 / 映射 / 自适应俯卧撑计数
├── control/                     可替换的输入后端
│   ├── base.py                  ControlSource 抽象接口 + ControlState
│   ├── keyboard.py              键盘实现（上下键模拟身体高度）
│   └── camera.py                摄像头实现（Pose Landmarker + 后台线程）
├── pose/
│   └── posture.py               手肘夹角 + 姿势矫正 / 俯卧撑计数（纯算法）
├── view/                        View 视图层（只负责画）
│   ├── assets.py                贴图加载 + 管道拼接
│   ├── pygame_view.py           Pygame 渲染 + 输入事件
│   └── tk_view.py               Tkinter 仪表盘（前端替换示例）
├── presenter/                   Presenter 表现层
│   └── game_presenter.py        串联 Model / View / ControlSource
├── tools/
│   └── camera_check.py          摄像头自检工具
├── tests/
│   └── smoke_test.py            无界面冒烟测试
└── docs/                        运行截图（报告用）
```

### 三层解耦

| 层 | 职责 | 不允许做的事 |
|---|---|---|
| Model | 小鸟/柱子/碰撞/分数/难度 | 不 import pygame、不知道输入从哪来 |
| View | 只把快照画到屏幕 | 不改游戏状态、不读游戏规则 |
| Presenter | 取控制量 -> 推进 Model -> 渲染 View | 不写游戏规则、不写绘制细节 |

层与层之间只传数据：Model 输出 `GameSnapshot`，ControlSource 输出 `ControlState`，
View 只吃 `GameSnapshot + HUD`。

---

## 5. 如何做「前端替换 / 后端替换」（课程要求的重点）

### 5.1 后端替换（推荐演示这个）

所有输入都被抽象成同一个接口：

```python
class ControlSource(ABC):
    def step(self, dt, *, up=False, down=False) -> ControlState: ...
```

`ControlState` 只有一个核心字段 `target_height`（0~1）。

所以 **把摄像头输入换成键盘输入，游戏、渲染一行都不用改**：

```bash
python main.py --control keyboard   # 后端 A：键盘
python main.py --control camera     # 后端 B：摄像头体感
```

你还可以再写一个 `MouseControlSource` / `GamepadControlSource`，
实现同一个 `step()` 即可接入 —— 这就是"替换后端实现完全不同的需求"。

### 5.2 前端替换（已实现，两种形态）

**① 游戏内切换（日常使用）**

准备界面点「专业模式」按钮，或随时按 **Tab**，
同一个窗口内从游戏画面切换成训练仪表盘。界面**不使用卡片框**，全部用线条表达。

核心是一条**轨迹预览曲线**：把后续每根柱子的缝隙中心点连起来，
画成一条连续曲线——因为缝隙中心本身按正弦摆动，曲线就是一条正弦波。

- 曲线左半段（已经过去的）画成淡灰色；
- 右半段是**接下来要跟的轨迹**，画成绿色实线，玩家可以提前预判走势；
- 绿色曲线上、下方各有一条**红色虚线**，是缝隙的上下边界——
  **碰到即出局**，相当于可视化的"不可触碰范围"；
- 背景有随世界滚动的竖向刻度线，每根柱子还画出竖直开口标记，
  两者一起向左移动，让"从右往左"的运动感看得出来；
- 玩家所在位置有一条竖直虚线，圆点跟着曲线上下起伏即可；
- 圆点与曲线之间有一条细连线，直观显示偏差；超出半个缝隙高度时圆点变红；
- 底部数值区用竖线分隔：分数、俯卧撑、速度、幅度、手肘。

**② 独立前端实现（架构演示）**

`view/tk_view.py` 是同一套后端的另一个 View 实现：

```bash
python main.py --control camera                          # 前端 A：Pygame
python main.py --control camera --view tk                # 前端 B：Tkinter
```

两个 View 消费完全相同的数据契约：

```python
def render(self, snap: GameSnapshot, hud: Dict) -> None: ...
```

替换前端时 `core/`、`pose/`、`control/`、`presenter/`、`audio/` **一行未改**，
应用性质从"娱乐游戏"变成"动作训练/分析工具"。

两个维度还可以自由组合，例如"键盘输入 + 仪表盘前端"：

```bash
python main.py --control keyboard --view tk
```

---

## 6. 可调参数（config.py）

| 参数 | 含义 |
|---|---|
| `SCROLL_SPEED_*` | 前进速度及随分数的增长 |
| `WAVE_LENGTH` | 正弦波一个周期有多长（越小越抖） |
| `WAVE_AMPLITUDE_*` | 波浪幅度及随分数的增长 |
| `GAP_HEIGHT` | 柱子缝隙高度（越小越难） |
| `BIRD_FOLLOW_RATE` | 小鸟跟随身体的紧度 |
| `PUSHUP_*` | 俯卧撑计数的自适应阈值 |
| `CAMERA_INDEX` | 摄像头编号（本机是 0，XiaoMi WebCam） |
| `CAMERA_GAIN` | 小鸟相对眼睛的放大倍数（1.0 = 严格贴在眼睛上） |
| `ENABLE_ELBOW_FEATURE` | 手肘检测开关（默认 True，见 3.2.2） |
| `SHOW_LANDMARKS` | 启动时是否显示关节点骨架（F1 可切换） |
| `COUNTDOWN_SECONDS` | 开局倒计时秒数（默认 3） |
| `WAVE_CENTER_FOLLOWS_FACE` | 缝隙中心是否跟着脸走（默认 False，固定屏幕中线） |
| `SHAKE_SECONDS` / `SHAKE_PIXELS` | 撞击震动时长与幅度（默认 0 = 关闭） |
| `BIRD_X_MIN` / `BIRD_X_MAX` | 摄像头模式下小鸟的水平活动范围 |

摄像头内部参数在 `control/camera.py` 的构造函数里：
`smooth_alpha`（平滑强度）、`detect_interval`（每几帧推理一次）、
`up_angle` / `down_angle`（手肘伸直/弯曲阈值）。

---

## 7. 音频与语音

### 7.1 背景音乐 / 音效

| 文件 | 来源 | 用途 |
|---|---|---|
| `bgm.wav` | 程序合成（`tools/make_bgm.py`） | 循环背景音乐，无版权问题 |
| `hit.wav` | Flappy Bird 素材集 | 撞柱瞬间 |
| `die.wav` | Flappy Bird 素材集 | 撞柱后约 0.3 秒 |
| `wing.wav` / `point.wav` | Flappy Bird 素材集 | 预留（扇翅 / 得分） |

BGM 是可复现的：想换风格直接改 `tools/make_bgm.py` 重新生成，
和弦、BPM、旋律都在里面。

音量在 `config.py`：`BGM_VOLUME`（默认 0.28）、`SFX_VOLUME`（默认 0.70）。
启动参数 `--no-audio` 可以整个关掉音频。

### 7.2 语音说「开始」

按优先级自动选择识别后端：

| 顺序 | 方案 | 说明 |
|---|---|---|
| 1 | **Windows 自带识别器**（首选） | 系统 zh-CN 语音引擎，离线、不用模型、延迟 <1 秒 |
| 2 | Vosk 离线模型 | 跨平台备选，需另下 ~42MB 模型（`tools/fetch_vosk_model.py`） |
| 3 | Google 在线 | 仅海外网络可用 |

实现方式：`audio/asr_stream.ps1` 用 `System.Speech` 加载一份**关键词语法**
（开始 / 开始游戏 / 启动），把识别范围锁死在这几个词上，
所以既快又不容易误触发；Python 通过子进程读取它的 stdout。

实测（用系统 TTS 合成"开始"喂给识别器）：

```
识别结果: 「开始」 置信度=0.99
WAV模式 -> backend: windows | text == '开始' | 触发: True
麦克风模式 -> status: '正在听…'
```

- 只在**准备界面**监听；**开局后自动挂起识别进程**，把麦克风释放掉；
- 说「开始」之后大约 0.5~1 秒就会开局；
- 没有识别器 / 没有麦克风时自动降级，空格键始终可用；
- `--no-voice` 可以关掉。

> 为什么弃用 Google：国内网络连不上 `www.google.com`（实测 4 秒超时），
> 原来的在线识别等于永远失败——这就是"说了没反应"的真正原因。

### 7.3 界面风格

整体沿用 Flappy Bird 的暖色调：奶油色圆角卡片 + 深棕描边 + 橙色强调色。

- **左上卡片**：分数（大字）+ 分隔线 + 速度；
- **右上卡片**：俯卧撑次数（大字）+ 分隔线 + 幅度；
- **右上角小胶囊**：手肘状态（绿色=到位，红色=不到位/手臂不在画面内）；
- **准备界面**：居中菜单卡片，中间的「开始游戏」按钮可以用鼠标点，
  也可以按空格或对着麦克风说「开始」。

所有文字在卡片内居中对齐，核心数字（分数、俯卧撑）用更大的字号。

### 7.4 撞击反馈（动画 + 音效）

撞到柱子的瞬间会依次播放三段音效，同时 BGM 停下：

| 时机 | 音效 |
|---|---|
| 撞击瞬间 | `hit.wav` |
| 0.35 秒后 | `die.wav` |
| 1.0 秒后（结算面板弹出） | `gameover.wav` —— 合成的"duing～"尾音 |

`gameover.wav` 由 `tools/make_gameover_sound.py` 合成（G4 滑到 C3 的衰减铃音），
不依赖任何外部素材。

动画方面：小鸟先被弹起、边转边落、落地后再弹两下。

**画面震动默认关闭**（`SHAKE_SECONDS = 0`）。想开就设成 0.2~0.3，
渲染时会先把世界画面放大 6% 再偏移，避免边缘露黑。

相关参数：`DEATH_BOUNCE_VY`、`DEATH_GRAVITY`、`DEATH_SPIN`、
`SHAKE_SECONDS`、`SHAKE_PIXELS`、`GAMEOVER_PANEL_DELAY`。

### 7.5 开局倒计时

按下开始后有 **3 秒**（`COUNTDOWN_SECONDS`）调整姿势：
这段时间小鸟跟随头部移动，但管道不滚动，便于调整到合适的位置。

---
## 8. 美术素材

贴图来自 Classic Flappy Bird 的公开重制版素材集：

- https://github.com/samuelcust/flappy-bird-assets

| 文件 | 用途 |
|---|---|
| `background-day.png` | 平铺的天空/城市背景 |
| `base.png` | 底部地面条 |
| `yellowbird-{up,mid,down}flap.png` | 小鸟三帧动画（按升降切换） |
| `pipe-green.png` | 管道（代码拆成管口 + 管身，拼任意高度） |
| `gameover.png` | 结束画面 |

姿态模型来自 MediaPipe 官方模型库：
`pose_landmarker_lite.task`（float16，约 5.5MB）。

所有贴图加载与裁剪逻辑集中在 `view/assets.py`：想换素材只改这个文件，
Model 与 Presenter 完全不受影响。

> 贴图版权归 Flappy Bird 原作者 Dong Nguyen 所有，本项目仅用于课程作业演示。

---

## 9. 已完成 / 待办

- [x] 基础版：正弦波浪通道 + 键盘控制 + 自动难度 + 计分
- [x] MVP 三层解耦 + ControlSource 抽象
- [x] Flappy Bird 贴图接入（背景/地面/小鸟三帧/管道/gameover）
- [x] 俯卧撑计数（高度信号，自适应阈值）
- [x] 手肘夹角 / 姿势矫正算法
- [x] 摄像头体感模式（Pose Landmarker + 后台线程）
- [x] AR 模式：摄像头画面当背景，小鸟贴在眼睛上（缝隙跟着脸走）
- [x] F1 显示识别点（眼睛红点 + 肩肘腕连线），方便确认机位
- [x] 未识别到人时不允许开始
- [x] 手臂跑出画面时提示"手臂不在画面内"，不再输出假的手肘角度
- [x] 重开（R / 空格）回到准备界面，不会一重开就秒死
- [x] 摄像头自检工具（tools/camera_check.py）
- [x] 前端替换：Tkinter 训练仪表盘（--view tk）
- [x] 手肘检测做成开关（受视场角限制默认关闭，代码保留）
- [ ] 摄像头实机长时间联调与参数微调
- [ ] 姿势矫正与小鸟高度联动（需要更广的视场角，暂缓）
- [x] 背景音乐（程序合成）+ 撞柱/结束音效
- [x] 语音说「开始」开局
- [ ] 技术报告与演示视频

---

## 10. 说明

- 项目允许使用大模型辅助开发，使用情况会在技术报告中说明。
