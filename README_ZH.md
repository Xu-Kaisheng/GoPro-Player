# GoPro GPS 数据叠加播放器

播放 GoPro 视频，**自动从 MP4 中解析 GPMF 元数据**，在画面上实时叠加 GPS、IMU 传感器数据。

[English](README.md)

---

## 功能概览

- **一键使用**：只需提供 GoPro MP4 文件，自动完成元数据提取和叠加播放
- **左上角 OSD 数据叠加**（半透明黑底 + 彩色文字 + 阴影）：
  - 视频时间（毫秒 / 秒）
  - GPS UTC 时间戳 + CTS 毫秒级对齐时间
  - GPS 定位：经纬度、海拔、2D/3D 速度、DOP、Fix 状态
  - IMU UTC 时间戳 + CTS 毫秒级对齐时间
  - IMU 加速度：XYZ 三轴分量、合加速度、传感器温度
- **底部进度条**：实时显示播放进度、当前时间和总时长
- **左下角帧信息**：当前帧号/总帧数、播放速度、暂停状态
- **右下角快捷键提示**：半透明显示所有操作按键
- **高帧率支持**：240fps 视频自动降采样到 ~30fps 播放，暂停后可逐帧浏览
- **变速播放**：0.5x ~ 8x，步进 0.5x，调速立即生效
- **数据缓存**：首次解析的 CSV 缓存到 `output/` 目录，再次运行自动跳过提取

---

## 环境要求

| 依赖 | 版本 | 说明 |
|------|------|------|
| Python | 3.10+ | 标准库已包含 csv, struct, datetime |
| opencv-python | 4.5+ | 视频解码与画面渲染 |
| numpy | 1.26+ | 图像数组操作（注意：OpenCV 4.5.x 不兼容 NumPy 2.x） |

安装依赖：

```bash
pip install opencv-python numpy
```

---

## 使用方法

### 播放视频（主要用法）

```bash
python gopro_player.py <GoPro视频文件.MP4>
```

**示例：**

```bash
# 指定视频文件
python gopro_player.py GX010628.MP4

# 指定完整路径
python gopro_player.py D:\GoPro\HERO11\GX010628.MP4

# 不带参数：默认加载脚本目录下的 GX010628.MP4
python gopro_player.py
```

**运行流程：**

1. 检查 `output/<视频名>-GPS9.csv` 和 `output/<视频名>-ACCL.csv` 是否存在
2. 若不存在，自动从 MP4 中提取 GPMF 元数据并生成 CSV
3. 加载 CSV 数据到内存
4. 打开视频窗口，开始播放并实时叠加传感器数据

### 仅提取数据（不播放）

```bash
python gpmf_extract.py <GoPro视频文件.MP4> [输出目录]
```

**示例：**

```bash
# 提取到默认的 output/ 目录
python gpmf_extract.py GX010628.MP4

# 指定输出目录
python gpmf_extract.py GX010628.MP4 D:\data\output
```

### 输出文件

首次运行后，`output/` 目录下会生成两个 CSV 文件：

```
output/
├── GX010628-GPS9.csv    # GPS 定位数据（~10Hz，约 415 条 / 42 秒视频）
└── GX010628-ACCL.csv    # 加速度数据（~200Hz，约 8385 条 / 42 秒视频）
```

**GPS9 CSV 字段说明：**

| 字段 | 含义 |
|------|------|
| `cts` | Camera Time Stamp，毫秒，与视频帧对齐用 |
| `date` | UTC 时间戳，格式 `2026-03-05T15:18:46.499Z` |
| `GPS (Lat.) [deg]` | 纬度（度） |
| `GPS (Long.) [deg]` | 经度（度） |
| `GPS (Alt.) [m]` | 海拔（米，海平面基准） |
| `GPS (2D) [m/s]` | 水平速度 |
| `GPS (3D) [m/s]` | 三维速度 |
| `GPS (days) [deg]` | 从 2000-01-01 起的天数 |
| `GPS (secs) [s]` | 当天秒数（含毫秒小数） |
| `GPS (DOP) [deg]` | 精度因子（越小越好） |
| `GPS (fix) [deg]` | 定位类型（0=无，2=2D，3=3D） |
| `altitude system` | 高度基准系统（MSLV = 平均海平面） |

**ACCL CSV 字段说明：**

| 字段 | 含义 |
|------|------|
| `cts` | Camera Time Stamp，毫秒 |
| `date` | UTC 时间戳（由 GPS 时间参考推算） |
| `Accelerometer [m/s²]` | X 轴加速度 |
| `1` | Y 轴加速度 |
| `2` | Z 轴加速度 |
| `temperature [°C]` | 传感器温度 |

---

## 播放器操作

### 键盘快捷键

播放器右下角也会显示快捷键提示。

| 按键 | 功能 | 说明 |
|------|------|------|
| `空格` | 暂停 / 继续播放 | 暂停时终端打印当前帧号和时间 |
| `→` 或 `D` | 下一帧 | 自动进入暂停，逐帧前进 |
| `←` 或 `A` | 上一帧 | 自动进入暂停，逐帧后退 |
| `↑` 或 `W` | 快进 5 秒 | 播放/暂停状态均可用 |
| `↓` 或 `S` | 后退 5 秒 | 播放/暂停状态均可用 |
| `+` 或 `=` | 加速 +0.5x | 最高 8.0x |
| `-` 或 `_` | 减速 -0.5x | 最低 0.5x |
| `E` | 导出视频 | 将带 OSD 叠加的完整视频导出为 MP4 到 `movie/` |
| `ESC` 或 `Q` | 退出播放器 | 关闭窗口也会退出 |

---

## 视频导出

将带 OSD 数据叠加的视频导出为 MP4 文件，保存到 `movie/` 目录。导出视频只包含 OSD 数据叠加和帧号，不包含进度条和快捷键提示。

### 使用方法

```bash
# 方式一：命令行直接导出（不打开播放窗口）
python gopro_player.py GX010628.MP4 --export

# 方式二：播放时按 E 键触发导出
```

### 输出

```
movie/
└── GX010628_overlay.mp4    # 带 GPS/IMU 数据叠加的完整视频
```

- 保持原始分辨率和帧率
- 每帧叠加左上角 GPS/IMU 数据面板
- 终端实时显示导出进度

---

## OSD 颜色说明

| 颜色 | 对应数据 |
|------|----------|
| **黄色** | 视频时间 |
| **橙色** | GPS 时间戳 / CTS |
| **绿色** | GPS 经纬度、海拔、速度、DOP、Fix |
| **青蓝色** | IMU 时间戳 / 加速度 / 温度 |
| **灰色** | 左下角帧信息、右下角快捷键、底部进度条时间 |
| **橙色进度条** | 已播放进度 |
| **白色圆点** | 进度条当前位置指示 |

---

## 项目结构

```
GoPro_GPS/
├── gopro_player.py     # 主程序：视频播放 + OSD 叠加 + 进度条 + 视频导出
├── gpmf_extract.py     # GPMF 解析器：从 MP4 二进制提取传感器数据到 CSV
├── output/             # 自动生成的 CSV 缓存目录
│   ├── *-GPS9.csv      #   GPS 定位数据
│   └── *-ACCL.csv      #   加速度数据
├── movie/              # 导出的叠加视频目录
│   └── *_overlay.mp4   #   带 OSD 叠加的 MP4 视频
├── README.md           # English documentation
└── README_ZH.md        # 本文件（中文文档）
```

**模块职责：**

- `gopro_player.py`：视频播放主循环、OSD 叠加渲染、进度条交互、键盘控制、视频导出。调用 `gpmf_extract` 模块自动提取数据。
- `gpmf_extract.py`：纯 Python 实现的 MP4 容器解析 + GPMF KLV 二进制解码。可独立运行，也可作为模块被导入。

---

## 技术实现

### GPMF 数据提取流程

```
MP4 文件
  └─ moov box
       └─ trak (handler_type = 'meta' → GoPro MET 轨道)
            └─ mdia → minf → stbl
                 ├─ stts  → 样本时间间隔
                 ├─ stsz  → 样本大小
                 ├─ stsc  → chunk-sample 映射
                 └─ stco  → chunk 在文件中的偏移
                      ↓
              逐样本读取 GPMF 二进制数据
                      ↓
              解析 KLV 嵌套结构: DEVC → STRM
                      ↓
              ├─ GPS9 流: 9 字段 × 32 字节/样本 → GPS CSV (Hero11+)
              ├─ GPS5 流: 5 字段 × 20 字节/样本 → GPS CSV (Hero5/6/7)
              └─ ACCL 流: 3 × int16 = 6 字节/样本  → ACCL CSV
```

### 关键设计

- **纯 Python**：不依赖 ffmpeg 或第三方 GPMF 库，直接解析 MP4 box 结构和 GPMF KLV 二进制
- **GPS 格式兼容**：自动识别 GPS9（Hero11+，每样本内嵌时间）和 GPS5（Hero5/6/7，时间来自 GPSU），统一输出为相同的 CSV 格式。HERO11+ 中 GPS5 和 GPS9 共存于同一 sample 的不同 STRM 流中，提取时在 sample 级别去重，优先使用 GPS9
- **GPS 时间精度**：GPS9 从 `days`（基于 2000-01-01）+ `secs` 精确计算；GPS5 从 GPSU 字符串插值，精度均达毫秒级
- **ACCL 时间回填**：以第一个 GPS 样本的 (CTS, UTC时间) 为参考点，按 CTS 差值推算每条 ACCL 记录的 UTC 时间
- **视频-传感器对齐**：通过 CTS 二分查找当前时间之前最近的传感器数据行
- **高帧率处理**：240fps 视频按 `frame_skip = round(fps/30)` 降采样播放，暂停后可精确到单帧
- **渲染优化**：暂停时缓存原始帧和已渲染帧，仅在帧位置或参数变化时重新渲染；OSD 背景仅在叠加区域做 alpha 混合
- **变速播放实现**：加速时同步增加跳帧数（`frame_skip = base_frame_skip * speed`），保持 ~30fps 显示刷新率

### GPS 与 IMU 时间戳说明

GPS 的 `date` 来自 GPS 卫星信号（独立时钟），ACCL 的 `date` 由相机内部 CTS 时钟推算。两者是独立时钟源，存在几十毫秒的自然漂移。加上 GPS 采样率仅 ~10Hz（每 100ms 一个点），而 ACCL ~200Hz（每 5ms 一个点），显示时 GPS 时间看起来会比 IMU "滞后"——这是传感器采样率的物理限制，非解析错误。

---

## 兼容性

- **操作系统**：Windows（已测试）、macOS、Linux
- **GoPro 型号**：支持所有使用 GPMF 格式的 GoPro 相机（HERO5 及以上），已在 HERO6 Black 和 HERO11 Black 上测试
- **视频格式**：GoPro 原始 MP4 文件（需包含 GoPro MET 元数据轨道）
