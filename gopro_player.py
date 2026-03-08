"""
GoPro 数据叠加播放器
输入 GoPro MP4 视频文件，自动从 GPMF 元数据中提取 GPS 和 IMU 数据，
在视频左上角叠加显示：GPS 时间戳(ms级)、GPS 定位数据、IMU 时间戳与加速度数据。
"""

import csv
import bisect
import cv2
import numpy as np
import sys
import os
import time
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))


def load_csv(filepath):
    """加载CSV文件，返回 (cts列表, 行数据列表)"""
    cts_list = []
    rows = []
    with open(filepath, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            cts = float(row['cts'])
            cts_list.append(cts)
            rows.append(row)
    return cts_list, rows


def find_nearest(cts_list, rows, target_ms):
    """二分查找找到 target_ms 之前最近的数据行（不超前取值，避免时间戳来回跳）"""
    if not cts_list:
        return None
    idx = bisect.bisect_right(cts_list, target_ms)
    if idx == 0:
        return rows[0]
    return rows[idx - 1]


def draw_text_shadow(frame, text, pos, font, font_scale, color, thickness):
    """带阴影的文字绘制"""
    x, y = pos
    cv2.putText(frame, text, (x + 1, y + 1), font, font_scale,
                (0, 0, 0), thickness + 1, cv2.LINE_AA)
    cv2.putText(frame, text, (x, y), font, font_scale,
                color, thickness, cv2.LINE_AA)


def draw_overlay(frame, video_time_ms, gps_cts, gps_rows, accl_cts, accl_rows):
    """在帧上绘制数据叠加层"""
    h, w = frame.shape[:2]

    scale = w / 1920.0
    font = cv2.FONT_HERSHEY_SIMPLEX
    font_scale = 0.7 * scale
    thickness = max(1, int(2.0 * scale))
    line_height = int(30 * scale)
    margin_x = int(16 * scale)
    margin_y = int(16 * scale)

    lines = []
    YELLOW = (0, 255, 255)
    ORANGE = (0, 180, 255)
    GREEN = (0, 255, 100)
    CYAN = (255, 220, 100)

    # 视频时间
    lines.append((f"Video: {video_time_ms:.1f} ms ({video_time_ms/1000:.3f} s)", YELLOW))

    # GPS 数据
    gps_row = find_nearest(gps_cts, gps_rows, video_time_ms)
    if gps_row:
        ts_str = gps_row.get('date', '')
        cts_val = float(gps_row['cts'])
        lines.append((f"GPS Time: {ts_str}", ORANGE))
        lines.append((f"GPS CTS:  {cts_val:.2f} ms", ORANGE))

        lat = float(gps_row.get('GPS (Lat.) [deg]', 0))
        lon = float(gps_row.get('GPS (Long.) [deg]', 0))
        alt = float(gps_row.get('GPS (Alt.) [m]', 0))
        spd2d = float(gps_row.get('GPS (2D) [m/s]', 0))
        spd3d = float(gps_row.get('GPS (3D) [m/s]', 0))
        dop = float(gps_row.get('GPS (DOP) [deg]', 0))
        fix = int(float(gps_row.get('GPS (fix) [deg]', 0)))

        lines.append((f"Lat: {lat:.7f}   Lon: {lon:.7f}", GREEN))
        lines.append((f"Alt: {alt:.1f} m   2D: {spd2d:.2f} m/s   3D: {spd3d:.2f} m/s", GREEN))
        lines.append((f"DOP: {dop:.1f}   Fix: {fix}", GREEN))

    # IMU 加速度
    accl_row = find_nearest(accl_cts, accl_rows, video_time_ms)
    if accl_row:
        imu_ts = accl_row.get('date', '')
        imu_cts = float(accl_row['cts'])
        if imu_ts:
            lines.append((f"IMU Time: {imu_ts}", CYAN))
        lines.append((f"IMU CTS:  {imu_cts:.2f} ms", CYAN))

        ax = float(accl_row.get('Accelerometer [m/s\u00b2]', 0))
        ay = float(accl_row.get('1', 0))
        az = float(accl_row.get('2', 0))
        temp = float(accl_row.get('temperature [\u00b0C]', 0))
        amag = (ax**2 + ay**2 + az**2) ** 0.5

        lines.append((f"Accel  X:{ax:+8.3f}  Y:{ay:+8.3f}  Z:{az:+8.3f}  m/s2", CYAN))
        lines.append((f"|Accel|: {amag:.3f} m/s2   Temp: {temp:.1f} C", CYAN))

    # 背景
    max_text_w = 0
    for text, _ in lines:
        (tw, th), _ = cv2.getTextSize(text, font, font_scale, thickness)
        max_text_w = max(max_text_w, tw)

    bg_w = max_text_w + margin_x * 3
    bg_h = line_height * len(lines) + margin_y * 2

    # 只在叠加区域做混合，避免拷贝整帧
    roi = frame[0:bg_h, 0:bg_w]
    dark = np.zeros_like(roi)
    cv2.addWeighted(roi, 0.35, dark, 0.65, 0, roi)

    # 绘制文字
    y = margin_y + line_height
    for text, color in lines:
        draw_text_shadow(frame, text, (margin_x, y), font, font_scale, color, thickness)
        y += line_height

    return frame


def draw_help_overlay(frame, width, height, bottom_margin=0):
    """在右下角绘制半透明快捷键提示"""
    scale = width / 1920.0
    font = cv2.FONT_HERSHEY_SIMPLEX
    font_scale = 0.6 * scale
    thickness = max(1, int(2.0 * scale))
    line_height = int(28 * scale)
    margin = int(14 * scale)

    help_lines = [
        "Space  Pause/Play",
        "D / ->  Next Frame",
        "A / <-  Prev Frame",
        "W / ^   +5s",
        "S / v   -5s",
        "+/-    Speed",
        "E      Export MP4",
        "Q/Esc  Quit",
    ]

    # 计算文字区域尺寸
    max_tw = 0
    for text in help_lines:
        (tw, _), _ = cv2.getTextSize(text, font, font_scale, thickness)
        max_tw = max(max_tw, tw)

    box_w = max_tw + margin * 3
    box_h = line_height * len(help_lines) + margin * 2

    x0 = width - box_w
    y1 = height - bottom_margin  # 底边位置（控制面板上方）
    y0 = y1 - box_h

    if y0 < 0:
        y0 = 0

    # 半透明背景
    roi = frame[y0:y1, x0:width]
    dark = np.zeros_like(roi)
    cv2.addWeighted(roi, 0.5, dark, 0.5, 0, roi)

    # 绘制文字
    color = (180, 180, 180)
    y = y0 + margin + line_height
    for text in help_lines:
        x = x0 + margin
        cv2.putText(frame, text, (x + 1, y + 1), font, font_scale,
                    (0, 0, 0), thickness + 1, cv2.LINE_AA)
        cv2.putText(frame, text, (x, y), font, font_scale,
                    color, thickness, cv2.LINE_AA)
        y += line_height


class ControlPanel:
    """视频播放器底部进度条面板（纯显示，不支持鼠标交互）"""

    # 颜色常量 (BGR)
    TRACK_BG = (80, 80, 80)
    TRACK_PLAYED = (0, 180, 255)
    KNOB_COLOR = (255, 255, 255)
    KNOB_SHADOW = (40, 40, 40)
    TIME_COLOR = (200, 200, 200)

    def __init__(self, width, height, fps, total_frames):
        self.width = width
        self.height = height
        self.fps = fps
        self.total_frames = max(total_frames, 1)
        self.scale = width / 1920.0
        s = self.scale

        # 面板尺寸
        self.PANEL_H = int(40 * s)
        self.panel_y = height - self.PANEL_H
        self.PANEL_PAD = int(10 * s)
        self.PROGRESS_H = max(int(6 * s), 3)
        self.PROGRESS_KNOB_R = max(int(10 * s), 5)

        # 进度条几何
        self.bar_x0 = int(70 * s)
        self.bar_x1 = width - int(70 * s)
        self.bar_cy = self.panel_y + self.PANEL_H // 2

        # 字体参数
        self.time_font_scale = max(0.45 * s, 0.3)
        self.time_thickness = max(1, int(1.5 * s))

    def _format_time(self, seconds):
        seconds = max(0, seconds)
        m, sec = divmod(int(seconds), 60)
        h, m = divmod(m, 60)
        if h > 0:
            return f"{h}:{m:02d}:{sec:02d}"
        return f"{m}:{sec:02d}"

    def draw(self, frame, frame_idx, paused, speed):
        s = self.scale

        # --- 半透明背景 ---
        roi = frame[self.panel_y:self.height, 0:self.width]
        dark = np.zeros_like(roi)
        cv2.addWeighted(roi, 0.3, dark, 0.7, 0, roi)

        # --- 进度条 ---
        bar_x0 = self.bar_x0
        bar_x1 = self.bar_x1
        bar_cy = self.bar_cy
        bar_w = bar_x1 - bar_x0
        half_h = max(self.PROGRESS_H // 2, 1)

        progress = frame_idx / max(self.total_frames - 1, 1)
        knob_x = int(bar_x0 + progress * bar_w)

        # 轨道背景
        cv2.rectangle(frame, (bar_x0, bar_cy - half_h), (bar_x1, bar_cy + half_h),
                      self.TRACK_BG, cv2.FILLED)
        cv2.circle(frame, (bar_x0, bar_cy), half_h, self.TRACK_BG, cv2.FILLED, cv2.LINE_AA)
        cv2.circle(frame, (bar_x1, bar_cy), half_h, self.TRACK_BG, cv2.FILLED, cv2.LINE_AA)

        # 已播放部分
        if knob_x > bar_x0:
            cv2.rectangle(frame, (bar_x0, bar_cy - half_h), (knob_x, bar_cy + half_h),
                          self.TRACK_PLAYED, cv2.FILLED)
            cv2.circle(frame, (bar_x0, bar_cy), half_h, self.TRACK_PLAYED, cv2.FILLED, cv2.LINE_AA)

        # 位置指示点
        cv2.circle(frame, (knob_x, bar_cy), self.PROGRESS_KNOB_R + 1,
                   self.KNOB_SHADOW, cv2.FILLED, cv2.LINE_AA)
        cv2.circle(frame, (knob_x, bar_cy), self.PROGRESS_KNOB_R,
                   self.KNOB_COLOR, cv2.FILLED, cv2.LINE_AA)

        # --- 时间文字 ---
        cur_text = self._format_time(frame_idx / self.fps)
        total_text = self._format_time(self.total_frames / self.fps)

        cv2.putText(frame, cur_text, (self.PANEL_PAD, bar_cy + int(5 * s)),
                    cv2.FONT_HERSHEY_SIMPLEX, self.time_font_scale,
                    self.TIME_COLOR, self.time_thickness, cv2.LINE_AA)

        (tw, _), _ = cv2.getTextSize(total_text, cv2.FONT_HERSHEY_SIMPLEX,
                                      self.time_font_scale, self.time_thickness)
        cv2.putText(frame, total_text, (self.width - self.PANEL_PAD - tw, bar_cy + int(5 * s)),
                    cv2.FONT_HERSHEY_SIMPLEX, self.time_font_scale,
                    self.TIME_COLOR, self.time_thickness, cv2.LINE_AA)


def render_frame(raw_frame, frame_idx, fps, total_frames, paused, speed,
                 gps_cts, gps_rows, accl_cts, accl_rows, width, height,
                 panel=None):
    """渲染一帧带叠加数据的画面"""
    display = raw_frame.copy()
    video_time_ms = (frame_idx / fps) * 1000.0
    draw_overlay(display, video_time_ms, gps_cts, gps_rows, accl_cts, accl_rows)

    scale = width / 1920.0
    if panel is not None:
        # 左下角帧信息（在控制面板上方）
        info = f"Frame: {frame_idx}/{total_frames}  Speed: {speed:.1f}x"
        if paused:
            info += "  [PAUSED]"
        info_y = height - panel.PANEL_H - int(10 * scale)
        draw_text_shadow(display, info, (int(16 * scale), info_y),
                         cv2.FONT_HERSHEY_SIMPLEX, 0.5 * scale, (200, 200, 200),
                         max(1, int(1.5 * scale)))
        draw_help_overlay(display, width, height, bottom_margin=panel.PANEL_H)
        panel.draw(display, frame_idx, paused, speed)
    else:
        # 无控制面板时的简单状态行（导出用）
        info = f"Frame: {frame_idx}/{total_frames}"
        draw_text_shadow(display, info, (int(16 * scale), height - int(16 * scale)),
                         cv2.FONT_HERSHEY_SIMPLEX, 0.5 * scale, (200, 200, 200),
                         max(1, int(1.5 * scale)))
        draw_help_overlay(display, width, height)

    return display


def window_closed(name):
    """检测 OpenCV 窗口是否已被用户关闭"""
    try:
        return cv2.getWindowProperty(name, cv2.WND_PROP_VISIBLE) < 1
    except cv2.error:
        return True


def export_video(video_path, fps, total_frames, width, height,
                 gps_cts, gps_rows, accl_cts, accl_rows):
    """将带 OSD 叠加的视频导出为 MP4 文件"""
    basename = os.path.splitext(os.path.basename(video_path))[0]
    movie_dir = os.path.join(SCRIPT_DIR, "movie")
    os.makedirs(movie_dir, exist_ok=True)
    output_path = os.path.join(movie_dir, f"{basename}_overlay.mp4")

    fourcc = cv2.VideoWriter_fourcc(*'mp4v')
    out = cv2.VideoWriter(output_path, fourcc, fps, (width, height))
    if not out.isOpened():
        print(f"[错误] 无法创建输出视频: {output_path}")
        return

    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        print(f"[错误] 无法打开视频: {video_path}")
        return

    print(f"\n开始导出: {output_path}")
    print(f"  分辨率: {width}x{height} @ {fps:.2f}fps, 共 {total_frames} 帧")

    scale = width / 1920.0
    frame_idx = 0
    last_pct = -1
    while True:
        ret, raw_frame = cap.read()
        if not ret:
            break

        video_time_ms = (frame_idx / fps) * 1000.0
        draw_overlay(raw_frame, video_time_ms, gps_cts, gps_rows, accl_cts, accl_rows)

        info = f"Frame: {frame_idx}/{total_frames}"
        draw_text_shadow(raw_frame, info, (int(16 * scale), height - int(16 * scale)),
                         cv2.FONT_HERSHEY_SIMPLEX, 0.5 * scale, (200, 200, 200),
                         max(1, int(1.5 * scale)))

        out.write(raw_frame)
        frame_idx += 1

        pct = int(frame_idx * 100 / total_frames)
        if pct != last_pct:
            print(f"\r  导出进度: {pct}% ({frame_idx}/{total_frames})", end='', flush=True)
            last_pct = pct

    cap.release()
    out.release()
    print(f"\n导出完成: {output_path}")
    print(f"  共 {frame_idx} 帧")


def main():
    video_path = os.path.join(SCRIPT_DIR, "GX010628.MP4")
    export_mode = '--export' in sys.argv
    args = [a for a in sys.argv[1:] if a != '--export']
    if args:
        video_path = args[0]

    if not os.path.exists(video_path):
        print(f"[错误] 视频文件不存在: {video_path}")
        sys.exit(1)

    # 自动提取 GPMF 数据
    basename = os.path.splitext(os.path.basename(video_path))[0]
    output_dir = os.path.join(SCRIPT_DIR, "output")
    gps_csv = os.path.join(output_dir, f"{basename}-GPS9.csv")
    accl_csv = os.path.join(output_dir, f"{basename}-ACCL.csv")

    if not os.path.exists(gps_csv) or not os.path.exists(accl_csv):
        print("CSV 数据不存在，正在从 MP4 中提取 GPMF 元数据...")
        from gpmf_extract import extract_from_mp4
        gps_csv, accl_csv = extract_from_mp4(video_path, output_dir)
        print()
    else:
        print(f"已找到缓存的 CSV 数据:")
        print(f"  GPS:  {gps_csv}")
        print(f"  ACCL: {accl_csv}")

    print("加载GPS数据...")
    gps_cts, gps_rows = load_csv(gps_csv)
    if gps_cts:
        print(f"  GPS数据: {len(gps_rows)} 条, CTS: {gps_cts[0]:.1f} - {gps_cts[-1]:.1f} ms")
    else:
        print("  GPS数据: 0 条 (该视频无GPS数据)")

    print("加载加速度数据...")
    accl_cts, accl_rows = load_csv(accl_csv)
    if accl_cts:
        print(f"  加速度数据: {len(accl_rows)} 条, CTS: {accl_cts[0]:.1f} - {accl_cts[-1]:.1f} ms")
    else:
        print("  加速度数据: 0 条 (该视频无ACCL数据)")

    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        print(f"[错误] 无法打开视频: {video_path}")
        sys.exit(1)

    fps = cap.get(cv2.CAP_PROP_FPS)
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    print(f"\n视频: {width}x{height} @ {fps:.2f}fps, {total_frames}帧, {total_frames/fps:.2f}秒")

    # --export 模式：直接导出，不打开播放窗口
    if export_mode:
        export_video(video_path, fps, total_frames, width, height,
                     gps_cts, gps_rows, accl_cts, accl_rows)
        cap.release()
        return

    print()
    print("=== 快捷键 ===")
    print("  空格       暂停/播放")
    print("  右/D       下一帧")
    print("  左/A       上一帧")
    print("  上/W       快进5秒")
    print("  下/S       后退5秒")
    print("  +/-        加速/减速")
    print("  E          导出带叠加的视频到 movie/")
    print("  ESC/Q      退出")
    print("===============")

    WIN = "GoPro Player"
    cv2.namedWindow(WIN, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(WIN, min(width, 1440), min(height, 810))

    # 创建控制面板（纯显示，无鼠标交互）
    panel = ControlPanel(width, height, fps, total_frames)

    # Windows 方向键键码 (cv2.waitKeyEx 返回的完整值)
    KEY_UP    = 2490368
    KEY_DOWN  = 2621440
    KEY_LEFT  = 2424832
    KEY_RIGHT = 2555904

    paused = False
    speed = 1.0
    frame_idx = 0
    base_frame_skip = max(1, int(round(fps / 30.0)))
    frame_skip = base_frame_skip

    cached_raw_frame = None  # 暂停时缓存原始帧
    need_render = True       # 是否需要重新 seek + 渲染
    prev_time = time.perf_counter()

    while True:
        # 窗口关闭检测
        if window_closed(WIN):
            break

        # ========== 播放状态 ==========
        if not paused:
            got_frame = False
            for _ in range(frame_skip):
                ret, raw_frame = cap.read()
                if ret:
                    got_frame = True
                    last_good_frame = raw_frame
            if not got_frame:
                # 真正到了末尾：连一帧都读不出来
                print("视频播放到末尾，已暂停")
                frame_idx = max(total_frames - 1, 0)
                paused = True
                need_render = True
                key = cv2.waitKeyEx(30)
                if key == -1:
                    continue
                # 后续由按键处理段处理
            else:
                frame_idx = int(cap.get(cv2.CAP_PROP_POS_FRAMES)) - 1

                display = render_frame(last_good_frame, frame_idx, fps,
                                       total_frames, paused, speed,
                                       gps_cts, gps_rows, accl_cts,
                                       accl_rows, width, height,
                                       panel=panel)
                cv2.imshow(WIN, display)
                cached_raw_frame = None
                need_render = True

                # 帧率控制：保持 ~30fps 显示刷新率，加速通过跳更多帧实现
                target_interval = base_frame_skip / fps
                elapsed = time.perf_counter() - prev_time
                wait_ms = max(1, int((target_interval - elapsed) * 1000))
                key = cv2.waitKeyEx(wait_ms)
                prev_time = time.perf_counter()

        # ========== 暂停状态 ==========
        else:
            if need_render:
                if cached_raw_frame is None:
                    # 需要从视频中读取新帧
                    cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
                    ret, raw_frame = cap.read()
                    if not ret:
                        frame_idx = max(frame_idx - 1, 0)
                        cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
                        ret, raw_frame = cap.read()
                        if not ret:
                            break
                    cached_raw_frame = raw_frame

                display = render_frame(cached_raw_frame, frame_idx, fps,
                                       total_frames, paused, speed,
                                       gps_cts, gps_rows,
                                       accl_cts, accl_rows, width, height,
                                       panel=panel)
                cv2.imshow(WIN, display)
                need_render = False

            # 30ms 短轮询，按键响应灵敏且不阻塞
            key = cv2.waitKeyEx(30)

        # ========== 按键处理 ==========
        if key == -1:
            continue

        if key == 27 or key == ord('q') or key == ord('Q'):
            break

        elif key == ord(' '):
            paused = not paused
            need_render = True
            if paused:
                video_time_ms = (frame_idx / fps) * 1000.0
                print(f"暂停 - Frame: {frame_idx}, Time: {video_time_ms:.1f}ms")
            else:
                prev_time = time.perf_counter()
                print("继续播放")

        elif key == KEY_RIGHT or key == ord('d') or key == ord('D'):
            frame_idx = min(frame_idx + 1, total_frames - 1)
            paused = True
            need_render = True
            cached_raw_frame = None

        elif key == KEY_LEFT or key == ord('a') or key == ord('A'):
            frame_idx = max(frame_idx - 1, 0)
            paused = True
            need_render = True
            cached_raw_frame = None

        elif key == KEY_UP or key == ord('w') or key == ord('W'):
            frame_idx = min(frame_idx + int(5 * fps), total_frames - 1)
            need_render = True
            cached_raw_frame = None
            if not paused:
                cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)

        elif key == KEY_DOWN or key == ord('s') or key == ord('S'):
            frame_idx = max(frame_idx - int(5 * fps), 0)
            need_render = True
            cached_raw_frame = None
            if not paused:
                cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)

        elif key == ord('+') or key == ord('='):
            speed = min(speed + 0.5, 8.0)
            frame_skip = max(1, int(round(base_frame_skip * speed)))
            need_render = True
            print(f"播放速度: {speed:.1f}x")

        elif key == ord('-') or key == ord('_'):
            speed = max(speed - 0.5, 0.5)
            frame_skip = max(1, int(round(base_frame_skip * speed)))
            need_render = True
            print(f"播放速度: {speed:.1f}x")

        elif key == ord('e') or key == ord('E'):
            print("\n开始导出视频（后台进行）...")
            export_video(video_path, fps, total_frames, width, height,
                         gps_cts, gps_rows, accl_cts, accl_rows)

    cap.release()
    cv2.destroyAllWindows()
    print("播放器已退出")


if __name__ == "__main__":
    main()
