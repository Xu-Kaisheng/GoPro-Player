# GoPro GPS Overlay Player

Play GoPro videos with **automatic GPMF metadata extraction** from MP4 files, overlaying real-time GPS and IMU sensor data on screen.

[中文文档](README_ZH.md)

---

## Features

- **One-command usage**: Just provide a GoPro MP4 file, metadata extraction and overlay playback are fully automatic
- **Top-left OSD overlay** (semi-transparent background + colored text + shadow):
  - Video time (ms / s)
  - GPS UTC timestamp + CTS millisecond-aligned time
  - GPS position: latitude, longitude, altitude, 2D/3D speed, DOP, fix status
  - IMU UTC timestamp + CTS millisecond-aligned time
  - IMU acceleration: XYZ components, magnitude, sensor temperature
- **Bottom progress bar**: Real-time playback progress with current time and total duration
- **Bottom-left frame info**: Current frame / total frames, playback speed, pause status
- **Bottom-right shortcut hints**: Semi-transparent key binding reference
- **High frame rate support**: 240fps video auto-downsampled to ~30fps playback, frame-by-frame browsing when paused
- **Variable speed playback**: 0.5x to 8x, 0.5x steps, takes effect immediately
- **Data caching**: Extracted CSV cached in `output/` directory, skipped on subsequent runs

---

## Requirements

| Dependency | Version | Notes |
|------------|---------|-------|
| Python | 3.10+ | Standard library includes csv, struct, datetime |
| opencv-python | 4.5+ | Video decoding and rendering |
| numpy | 1.26+ | Image array operations (Note: OpenCV 4.5.x incompatible with NumPy 2.x) |

Install dependencies:

```bash
pip install opencv-python numpy
```

---

## Usage

### Play Video (Primary)

```bash
python gopro_player.py <GoPro_video.MP4>
```

**Examples:**

```bash
# Specify video file
python gopro_player.py GX010628.MP4

# Full path
python gopro_player.py D:\GoPro\HERO11\GX010628.MP4

# No arguments: loads GX010628.MP4 from script directory
python gopro_player.py
```

**Workflow:**

1. Check if `output/<video_name>-GPS9.csv` and `output/<video_name>-ACCL.csv` exist
2. If not, automatically extract GPMF metadata from MP4 and generate CSV
3. Load CSV data into memory
4. Open video window, start playback with real-time sensor data overlay

### Extract Data Only (No Playback)

```bash
python gpmf_extract.py <GoPro_video.MP4> [output_directory]
```

**Examples:**

```bash
# Extract to default output/ directory
python gpmf_extract.py GX010628.MP4

# Specify output directory
python gpmf_extract.py GX010628.MP4 D:\data\output
```

### Output Files

After first run, two CSV files are generated in the `output/` directory:

```
output/
├── GX010628-GPS9.csv    # GPS data (~10Hz, ~415 records / 42s video)
└── GX010628-ACCL.csv    # Accelerometer data (~200Hz, ~8385 records / 42s video)
```

**GPS9 CSV Fields:**

| Field | Description |
|-------|-------------|
| `cts` | Camera Time Stamp in milliseconds, used for video frame alignment |
| `date` | UTC timestamp, format `2026-03-05T15:18:46.499Z` |
| `GPS (Lat.) [deg]` | Latitude (degrees) |
| `GPS (Long.) [deg]` | Longitude (degrees) |
| `GPS (Alt.) [m]` | Altitude (meters, mean sea level) |
| `GPS (2D) [m/s]` | Horizontal speed |
| `GPS (3D) [m/s]` | 3D speed |
| `GPS (days) [deg]` | Days since 2000-01-01 |
| `GPS (secs) [s]` | Seconds of day (with millisecond decimals) |
| `GPS (DOP) [deg]` | Dilution of Precision (lower is better) |
| `GPS (fix) [deg]` | Fix type (0=none, 2=2D, 3=3D) |
| `altitude system` | Altitude reference system (MSLV = Mean Sea Level) |

**ACCL CSV Fields:**

| Field | Description |
|-------|-------------|
| `cts` | Camera Time Stamp in milliseconds |
| `date` | UTC timestamp (computed from GPS time reference) |
| `Accelerometer [m/s²]` | X-axis acceleration |
| `1` | Y-axis acceleration |
| `2` | Z-axis acceleration |
| `temperature [°C]` | Sensor temperature |

---

## Player Controls

### Keyboard Shortcuts

Shortcut hints are also displayed in the bottom-right corner of the player.

| Key | Function | Notes |
|-----|----------|-------|
| `Space` | Pause / Resume | Prints current frame and time to terminal when paused |
| `→` or `D` | Next frame | Auto-pauses, step forward |
| `←` or `A` | Previous frame | Auto-pauses, step backward |
| `↑` or `W` | Skip forward 5s | Works in both play and pause states |
| `↓` or `S` | Skip backward 5s | Works in both play and pause states |
| `+` or `=` | Speed up +0.5x | Max 8.0x |
| `-` or `_` | Slow down -0.5x | Min 0.5x |
| `E` | Export video | Export full video with OSD overlay as MP4 to `movie/` |
| `ESC` or `Q` | Quit | Closing the window also quits |

---

## Video Export

Export video with OSD data overlay as MP4 to the `movie/` directory. Exported video includes OSD overlay and frame number only, without progress bar or shortcut hints.

### Usage

```bash
# Option 1: Export directly from command line (no player window)
python gopro_player.py GX010628.MP4 --export

# Option 2: Press E during playback
```

### Output

```
movie/
└── GX010628_overlay.mp4    # Video with GPS/IMU data overlay
```

- Preserves original resolution and frame rate
- Each frame includes top-left GPS/IMU data panel
- Real-time export progress displayed in terminal

---

## OSD Color Scheme

| Color | Data |
|-------|------|
| **Yellow** | Video time |
| **Orange** | GPS timestamp / CTS |
| **Green** | GPS coordinates, altitude, speed, DOP, fix |
| **Cyan** | IMU timestamp / acceleration / temperature |
| **Gray** | Frame info, shortcut hints, progress bar time |
| **Orange bar** | Played progress |
| **White dot** | Current position indicator |

---

## Project Structure

```
GoPro_GPS/
├── gopro_player.py     # Main program: video playback + OSD overlay + progress bar + export
├── gpmf_extract.py     # GPMF parser: extract sensor data from MP4 binary to CSV
├── output/             # Auto-generated CSV cache directory
│   ├── *-GPS9.csv      #   GPS data
│   └── *-ACCL.csv      #   Accelerometer data
├── movie/              # Exported overlay video directory
│   └── *_overlay.mp4   #   MP4 video with OSD overlay
├── README.md           # This file
└── README_ZH.md        # Chinese documentation
```

**Module Responsibilities:**

- `gopro_player.py`: Video playback loop, OSD overlay rendering, progress bar, keyboard controls, video export. Calls `gpmf_extract` module for automatic data extraction.
- `gpmf_extract.py`: Pure Python MP4 container parsing + GPMF KLV binary decoding. Can run standalone or be imported as a module.

---

## Technical Details

### GPMF Data Extraction Pipeline

```
MP4 File
  └─ moov box
       └─ trak (handler_type = 'meta' → GoPro MET track)
            └─ mdia → minf → stbl
                 ├─ stts  → sample time deltas
                 ├─ stsz  → sample sizes
                 ├─ stsc  → chunk-to-sample mapping
                 └─ stco  → chunk offsets in file
                      ↓
              Read GPMF binary data per sample
                      ↓
              Parse KLV nested structure: DEVC → STRM
                      ↓
              ├─ GPS9 stream: 9 fields × 32 bytes/sample → GPS CSV (Hero11+)
              ├─ GPS5 stream: 5 fields × 20 bytes/sample → GPS CSV (Hero5/6/7)
              └─ ACCL stream: 3 × int16 = 6 bytes/sample → ACCL CSV
```

### Key Design Decisions

- **Pure Python**: No ffmpeg or third-party GPMF libraries, directly parses MP4 box structure and GPMF KLV binary
- **GPS format compatibility**: Auto-detects GPS9 (Hero11+, per-sample embedded time) and GPS5 (Hero5/6/7, time from GPSU), unified CSV output format. On HERO11+, GPS5 and GPS9 coexist in different STRM streams within the same sample; deduplication at sample level prioritizes GPS9
- **GPS time precision**: GPS9 computes from `days` (epoch 2000-01-01) + `secs`; GPS5 interpolates from GPSU string; both achieve millisecond precision
- **ACCL time backfill**: Uses the first GPS sample's (CTS, UTC time) as reference point, computes each ACCL record's UTC time by CTS offset
- **Video-sensor alignment**: Binary search (`bisect_right`) finds the most recent sensor data row before current video time
- **High frame rate handling**: 240fps video downsampled via `frame_skip = round(fps/30)`, single-frame precision when paused
- **Rendering optimization**: Raw frame cached during pause, re-rendered only on frame position or parameter changes; OSD background alpha-blended only on overlay region
- **Variable speed playback**: Speed changes scale the frame skip count (`frame_skip = base_frame_skip * speed`), maintaining ~30fps display refresh rate

### GPS vs IMU Timestamp Discrepancy

GPS `date` originates from GPS satellite signals (independent atomic clock), while ACCL `date` is computed from the camera's internal CTS clock. These are independent clock sources with natural drift of tens of milliseconds. Combined with GPS sampling at only ~10Hz (one point per 100ms) versus ACCL at ~200Hz (one point per 5ms), GPS time may appear to "lag" behind IMU on display. This is a physical limitation of sensor sampling rates, not a parsing error.

---

## Compatibility

- **OS**: Windows (tested), macOS, Linux
- **GoPro models**: All GoPro cameras using GPMF format (HERO5 and above), tested on HERO6 Black and HERO11 Black
- **Video format**: GoPro original MP4 files (must contain GoPro MET metadata track)
