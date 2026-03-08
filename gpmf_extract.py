"""
GPMF (GoPro Metadata Format) 解析器
从 GoPro MP4 文件中提取 GPS9 和 ACCL 数据，输出为 CSV。
纯 Python 实现，无需 ffmpeg 或第三方 GPMF 库。
"""

import struct
import os
import csv
import datetime


def read_box_header(f):
    """读取 MP4 box 头部，返回 (box_type, box_size, data_start)"""
    pos = f.tell()
    header = f.read(8)
    if len(header) < 8:
        return None, 0, 0
    size, box_type = struct.unpack('>I4s', header)
    box_type = box_type.decode('latin-1')
    data_start = pos + 8
    if size == 1:
        size = struct.unpack('>Q', f.read(8))[0]
        data_start = pos + 16
    elif size == 0:
        cur = f.tell()
        f.seek(0, 2)
        size = f.tell() - pos
        f.seek(cur)
    return box_type, size, data_start


def find_box(f, start, end, target_type):
    """在 [start, end) 范围内查找指定类型的 box，返回 (data_start, box_end) 或 None"""
    f.seek(start)
    while f.tell() < end:
        pos = f.tell()
        box_type, box_size, data_start = read_box_header(f)
        if box_type is None or box_size < 8:
            break
        box_end = pos + box_size
        if box_type == target_type:
            return data_start, box_end
        f.seek(box_end)
    return None


def find_all_boxes(f, start, end, target_type):
    """查找所有指定类型的 box"""
    results = []
    f.seek(start)
    while f.tell() < end:
        pos = f.tell()
        box_type, box_size, data_start = read_box_header(f)
        if box_type is None or box_size < 8:
            break
        box_end = pos + box_size
        if box_type == target_type:
            results.append((data_start, box_end))
        f.seek(box_end)
    return results


def find_gopro_met_track(f, file_size):
    """找到 GoPro MET 元数据轨道，返回 (trak_data_start, trak_end) 或 None"""
    moov = find_box(f, 0, file_size, 'moov')
    if not moov:
        return None

    traks = find_all_boxes(f, moov[0], moov[1], 'trak')
    for trak_start, trak_end in traks:
        mdia = find_box(f, trak_start, trak_end, 'mdia')
        if not mdia:
            continue
        hdlr = find_box(f, mdia[0], mdia[1], 'hdlr')
        if not hdlr:
            continue
        f.seek(hdlr[0])
        hdlr_data = f.read(hdlr[1] - hdlr[0])
        if len(hdlr_data) >= 12:
            handler_type = hdlr_data[8:12].decode('latin-1', errors='replace')
            if handler_type == 'meta':
                return trak_start, trak_end
    return None


def read_stbl_info(f, trak_start, trak_end):
    """从 trak 中读取 stbl 的 stts, stsz, stco/co64 信息"""
    mdia = find_box(f, trak_start, trak_end, 'mdia')
    if not mdia:
        return None

    # 读取 mdhd 获取 timescale
    mdhd = find_box(f, mdia[0], mdia[1], 'mdhd')
    timescale = 1000
    if mdhd:
        f.seek(mdhd[0])
        mdhd_data = f.read(mdhd[1] - mdhd[0])
        version = mdhd_data[0]
        if version == 0:
            timescale = struct.unpack('>I', mdhd_data[12:16])[0]
        else:
            timescale = struct.unpack('>I', mdhd_data[20:24])[0]

    minf = find_box(f, mdia[0], mdia[1], 'minf')
    if not minf:
        return None
    stbl = find_box(f, minf[0], minf[1], 'stbl')
    if not stbl:
        return None

    # stts
    stts_box = find_box(f, stbl[0], stbl[1], 'stts')
    sample_deltas = []
    if stts_box:
        f.seek(stts_box[0])
        stts_data = f.read(stts_box[1] - stts_box[0])
        entry_count = struct.unpack('>I', stts_data[4:8])[0]
        for i in range(entry_count):
            sc, sd = struct.unpack('>II', stts_data[8 + i * 8:16 + i * 8])
            sample_deltas.extend([sd] * sc)

    # stsz
    stsz_box = find_box(f, stbl[0], stbl[1], 'stsz')
    sample_sizes = []
    if stsz_box:
        f.seek(stsz_box[0])
        stsz_data = f.read(stsz_box[1] - stsz_box[0])
        default_size = struct.unpack('>I', stsz_data[4:8])[0]
        sample_count = struct.unpack('>I', stsz_data[8:12])[0]
        if default_size != 0:
            sample_sizes = [default_size] * sample_count
        else:
            for i in range(sample_count):
                sz = struct.unpack('>I', stsz_data[12 + i * 4:16 + i * 4])[0]
                sample_sizes.append(sz)

    # stco 或 co64
    chunk_offsets = []
    stco_box = find_box(f, stbl[0], stbl[1], 'stco')
    if stco_box:
        f.seek(stco_box[0])
        stco_data = f.read(stco_box[1] - stco_box[0])
        entry_count = struct.unpack('>I', stco_data[4:8])[0]
        for i in range(entry_count):
            chunk_offsets.append(struct.unpack('>I', stco_data[8 + i * 4:12 + i * 4])[0])
    else:
        co64_box = find_box(f, stbl[0], stbl[1], 'co64')
        if co64_box:
            f.seek(co64_box[0])
            co64_data = f.read(co64_box[1] - co64_box[0])
            entry_count = struct.unpack('>I', co64_data[4:8])[0]
            for i in range(entry_count):
                chunk_offsets.append(struct.unpack('>Q', co64_data[8 + i * 8:16 + i * 8])[0])

    # stsc
    stsc_box = find_box(f, stbl[0], stbl[1], 'stsc')
    stsc_entries = []
    if stsc_box:
        f.seek(stsc_box[0])
        stsc_data = f.read(stsc_box[1] - stsc_box[0])
        entry_count = struct.unpack('>I', stsc_data[4:8])[0]
        for i in range(entry_count):
            fc, spc, sdi = struct.unpack('>III', stsc_data[8 + i * 12:20 + i * 12])
            stsc_entries.append((fc, spc, sdi))

    # 构建每个 sample 的 offset
    # 根据 stsc 将 chunk 映射到 sample
    sample_offsets = []
    sample_idx = 0
    for chunk_idx in range(len(chunk_offsets)):
        # 确定该 chunk 有多少个 sample
        spc = 1
        for fc, s, _ in stsc_entries:
            if chunk_idx + 1 >= fc:
                spc = s
        offset = chunk_offsets[chunk_idx]
        for _ in range(spc):
            if sample_idx < len(sample_sizes):
                sample_offsets.append(offset)
                offset += sample_sizes[sample_idx]
                sample_idx += 1

    return {
        'timescale': timescale,
        'sample_deltas': sample_deltas,
        'sample_sizes': sample_sizes,
        'sample_offsets': sample_offsets,
    }


def parse_gpmf_stream(data, offset=0, end=None):
    """解析 GPMF KLV 数据，返回嵌套结构"""
    if end is None:
        end = len(data)
    entries = []
    while offset < end - 7:
        key = data[offset:offset + 4].decode('latin-1', errors='replace')
        type_val = data[offset + 4]
        struct_size = data[offset + 5]
        repeat = struct.unpack('>H', data[offset + 6:offset + 8])[0]
        data_size = struct_size * repeat
        padded_size = (data_size + 3) & ~3

        entry = {
            'key': key,
            'type': type_val,
            'struct_size': struct_size,
            'repeat': repeat,
            'offset': offset + 8,
            'data_size': data_size,
        }

        if type_val == 0:  # 容器
            entry['children'] = parse_gpmf_stream(data, offset + 8, offset + 8 + padded_size)
        else:
            entry['raw'] = data[offset + 8:offset + 8 + data_size]

        entries.append(entry)
        offset += 8 + padded_size
    return entries


def find_streams(entries):
    """从 DEVC 顶层找到所有 STRM"""
    streams = []
    for e in entries:
        if e['key'] == 'DEVC' and 'children' in e:
            for child in e['children']:
                if child['key'] == 'STRM' and 'children' in child:
                    streams.append(child['children'])
    return streams


def get_field(stream_children, key):
    """从 stream children 中找指定 key 的 entry"""
    for e in stream_children:
        if e['key'] == key:
            return e
    return None


def extract_accl(stream_children):
    """提取 ACCL 数据，返回 (stmp, scale, temp, samples)"""
    accl_entry = get_field(stream_children, 'ACCL')
    if not accl_entry:
        return None

    scal_entry = get_field(stream_children, 'SCAL')
    scale = 1
    if scal_entry and scal_entry['raw']:
        if scal_entry['type'] == ord('s'):
            scale = struct.unpack('>h', scal_entry['raw'][:2])[0]
        elif scal_entry['type'] == ord('l'):
            scale = struct.unpack('>i', scal_entry['raw'][:4])[0]

    stmp_entry = get_field(stream_children, 'STMP')
    stmp = 0
    if stmp_entry and stmp_entry['raw']:
        stmp = struct.unpack('>Q', stmp_entry['raw'][:8])[0]

    tmpc_entry = get_field(stream_children, 'TMPC')
    temp = 0.0
    if tmpc_entry and tmpc_entry['raw']:
        temp = struct.unpack('>f', tmpc_entry['raw'][:4])[0]

    raw = accl_entry['raw']
    repeat = accl_entry['repeat']
    samples = []
    for i in range(repeat):
        ax, ay, az = struct.unpack('>3h', raw[i * 6:(i + 1) * 6])
        samples.append((ax / scale, ay / scale, az / scale))

    return stmp, scale, temp, samples


def extract_gps5(stream_children):
    """提取 GPS5 数据 (GoPro Hero5/6/7)，返回 (stmp, gpsu, gpsf, gpsp, scal, samples)
    GPS5 字段: lat, lon, alt, speed_2d, speed_3d (5 x int32 = 20 bytes/sample)
    """
    gps5_entry = get_field(stream_children, 'GPS5')
    if not gps5_entry:
        return None

    scal_entry = get_field(stream_children, 'SCAL')
    scal = [1] * 5
    if scal_entry and scal_entry['raw']:
        if scal_entry['type'] == ord('l'):
            n = min(scal_entry['repeat'], 5)
            scal = [struct.unpack('>i', scal_entry['raw'][i * 4:(i + 1) * 4])[0] for i in range(n)]

    stmp_entry = get_field(stream_children, 'STMP')
    stmp = 0
    if stmp_entry and stmp_entry['raw']:
        stmp = struct.unpack('>Q', stmp_entry['raw'][:8])[0]

    gpsu_entry = get_field(stream_children, 'GPSU')
    gpsu = ''
    if gpsu_entry and gpsu_entry['raw']:
        gpsu = gpsu_entry['raw'].decode('latin-1', errors='replace').strip('\x00')

    gpsf_entry = get_field(stream_children, 'GPSF')
    gpsf = 0
    if gpsf_entry and gpsf_entry['raw']:
        gpsf = struct.unpack('>I', gpsf_entry['raw'][:4])[0]

    gpsp_entry = get_field(stream_children, 'GPSP')
    gpsp = 0
    if gpsp_entry and gpsp_entry['raw']:
        gpsp = struct.unpack('>H', gpsp_entry['raw'][:2])[0]

    raw = gps5_entry['raw']
    repeat = gps5_entry['repeat']
    samples = []
    for i in range(repeat):
        chunk = raw[i * 20:(i + 1) * 20]
        if len(chunk) < 20:
            break
        vals = struct.unpack('>5i', chunk)
        sample = {
            'lat': vals[0] / scal[0],
            'lon': vals[1] / scal[1],
            'alt': vals[2] / scal[2],
            'speed_2d': vals[3] / scal[3],
            'speed_3d': vals[4] / scal[4],
        }
        samples.append(sample)

    return stmp, gpsu, gpsf, gpsp, scal, samples


def extract_gps9(stream_children):
    """提取 GPS9 数据，返回 (stmp, gpsu, gpsf, gpsp, gpsa, scal, samples)"""
    gps9_entry = get_field(stream_children, 'GPS9')
    if not gps9_entry:
        return None

    scal_entry = get_field(stream_children, 'SCAL')
    scal = [1] * 9
    if scal_entry and scal_entry['raw']:
        if scal_entry['type'] == ord('l'):
            n = min(scal_entry['repeat'], 9)
            scal = [struct.unpack('>i', scal_entry['raw'][i * 4:(i + 1) * 4])[0] for i in range(n)]

    stmp_entry = get_field(stream_children, 'STMP')
    stmp = 0
    if stmp_entry and stmp_entry['raw']:
        stmp = struct.unpack('>Q', stmp_entry['raw'][:8])[0]

    gpsu_entry = get_field(stream_children, 'GPSU')
    gpsu = ''
    if gpsu_entry and gpsu_entry['raw']:
        gpsu = gpsu_entry['raw'].decode('latin-1', errors='replace').strip('\x00')

    gpsf_entry = get_field(stream_children, 'GPSF')
    gpsf = 0
    if gpsf_entry and gpsf_entry['raw']:
        gpsf = struct.unpack('>I', gpsf_entry['raw'][:4])[0]

    gpsp_entry = get_field(stream_children, 'GPSP')
    gpsp = 0
    if gpsp_entry and gpsp_entry['raw']:
        gpsp = struct.unpack('>H', gpsp_entry['raw'][:2])[0]

    gpsa_entry = get_field(stream_children, 'GPSA')
    gpsa = ''
    if gpsa_entry and gpsa_entry['raw']:
        gpsa = gpsa_entry['raw'].decode('latin-1', errors='replace').strip('\x00')

    raw = gps9_entry['raw']
    repeat = gps9_entry['repeat']
    samples = []
    for i in range(repeat):
        chunk = raw[i * 32:(i + 1) * 32]
        if len(chunk) < 32:
            break
        vals = struct.unpack('>7i2h', chunk)
        sample = {
            'lat': vals[0] / scal[0],
            'lon': vals[1] / scal[1],
            'alt': vals[2] / scal[2],
            'speed_2d': vals[3] / scal[3],
            'speed_3d': vals[4] / scal[4],
            'days': vals[5] / scal[5],
            'secs': vals[6] / scal[6],
            'dop': vals[7] / scal[7],
            'fix': vals[8] / scal[8],
        }
        samples.append(sample)

    return stmp, gpsu, gpsf, gpsp, gpsa, scal, samples


def gpsu_to_datetime(gpsu_str):
    """将 GPSU 字符串 (YYMMDDHHMMSS.sss) 转为 datetime"""
    try:
        date_part = gpsu_str[:12]
        frac_part = gpsu_str[12:] if len(gpsu_str) > 12 else ''
        dt = datetime.datetime.strptime(date_part, '%y%m%d%H%M%S')
        if frac_part.startswith('.'):
            ms = int(float(frac_part) * 1000000)
            dt = dt.replace(microsecond=ms)
        return dt
    except Exception:
        return None


# GoPro GPS9 的 days 字段基准：2000-01-01
GPS_DAYS_EPOCH = datetime.datetime(2000, 1, 1, tzinfo=datetime.timezone.utc)


def gps_days_secs_to_datetime(days, secs):
    """将 GoPro GPS days + secs 转为 UTC datetime 字符串。
    days 是从 2000-01-01 起的天数，secs 是当天秒数（含小数）。"""
    try:
        dt = GPS_DAYS_EPOCH + datetime.timedelta(days=int(days), seconds=secs)
        ms = int((secs % 1) * 1000)
        return dt.strftime('%Y-%m-%dT%H:%M:%S.') + f"{ms:03d}Z"
    except Exception:
        return ''


def extract_from_mp4(mp4_path, output_dir):
    """
    从 GoPro MP4 文件中提取 GPS9 和 ACCL 数据到 CSV 文件。
    返回 (gps_csv_path, accl_csv_path)
    """
    os.makedirs(output_dir, exist_ok=True)
    basename = os.path.splitext(os.path.basename(mp4_path))[0]
    gps_csv_path = os.path.join(output_dir, f'{basename}-GPS9.csv')
    accl_csv_path = os.path.join(output_dir, f'{basename}-ACCL.csv')

    print(f"解析 MP4 文件: {mp4_path}")

    with open(mp4_path, 'rb') as f:
        f.seek(0, 2)
        file_size = f.tell()

        # 找到 GoPro MET track
        trak = find_gopro_met_track(f, file_size)
        if not trak:
            raise RuntimeError("未找到 GoPro MET 元数据轨道，该文件可能不是 GoPro 视频")

        stbl_info = read_stbl_info(f, trak[0], trak[1])
        if not stbl_info:
            raise RuntimeError("无法读取元数据轨道的样本表信息")

        timescale = stbl_info['timescale']
        sample_count = len(stbl_info['sample_sizes'])
        print(f"  元数据轨道: {sample_count} 个样本, timescale={timescale}")

        # 计算每个 sample 的时间戳 (ms)
        sample_times_ms = []
        t = 0
        for i, delta in enumerate(stbl_info['sample_deltas']):
            sample_times_ms.append(t * 1000.0 / timescale)
            t += delta
        # 补齐
        while len(sample_times_ms) < sample_count:
            sample_times_ms.append(sample_times_ms[-1] if sample_times_ms else 0)

        # 逐个样本解析
        all_gps_rows = []
        all_accl_rows = []
        # 用于 ACCL date 的参考：从 GPS 的 (cts, datetime) 插值
        gps_time_ref_cts = None   # 第一个 GPS 样本的 cts (ms)
        gps_time_ref_epoch = None  # 对应的 datetime

        for si in range(sample_count):
            offset = stbl_info['sample_offsets'][si]
            size = stbl_info['sample_sizes'][si]
            f.seek(offset)
            data = f.read(size)

            entries = parse_gpmf_stream(data)
            streams = find_streams(entries)

            # 先扫描所有 stream，确定该 sample 是否含有 GPS9
            # （一个 GPMF sample 中 GPS5 和 GPS9 可能在不同的 STRM 里，
            #  需要在 sample 级别判断，有 GPS9 就跳过 GPS5 避免重复）
            sample_has_gps9 = any(
                get_field(stream, 'GPS9') is not None for stream in streams
            )

            for stream in streams:
                # ACCL
                accl_result = extract_accl(stream)
                if accl_result:
                    stmp, scale, temp, samples = accl_result
                    n = len(samples)
                    stmp_ms = stmp / 1000.0
                    delta = stbl_info['sample_deltas'][min(si, len(stbl_info['sample_deltas']) - 1)]
                    interval_ms = delta * 1000.0 / timescale
                    for i, (ax, ay, az) in enumerate(samples):
                        cts = stmp_ms + (i / n) * interval_ms
                        all_accl_rows.append({
                            'cts': cts,
                            'ax': ax,
                            'ay': ay,
                            'az': az,
                            'temp': temp,
                        })

                # GPS9 (Hero11+)
                gps9_result = extract_gps9(stream)
                if gps9_result:
                    stmp, gpsu, gpsf, gpsp, gpsa, scal, samples = gps9_result
                    stmp_ms = stmp / 1000.0
                    delta = stbl_info['sample_deltas'][min(si, len(stbl_info['sample_deltas']) - 1)]
                    interval_ms = delta * 1000.0 / timescale
                    n = len(samples)
                    for i, s in enumerate(samples):
                        cts = stmp_ms + (i / n) * interval_ms
                        date_str = gps_days_secs_to_datetime(s['days'], s['secs'])
                        # 记录参考点用于 ACCL date 计算
                        if gps_time_ref_cts is None and s['days'] > 0:
                            gps_time_ref_cts = cts
                            gps_time_ref_epoch = GPS_DAYS_EPOCH + datetime.timedelta(
                                days=int(s['days']), seconds=s['secs'])
                        all_gps_rows.append({
                            'cts': cts,
                            'date': date_str,
                            'lat': s['lat'],
                            'lon': s['lon'],
                            'alt': s['alt'],
                            'speed_2d': s['speed_2d'],
                            'speed_3d': s['speed_3d'],
                            'days': s['days'],
                            'secs': s['secs'],
                            'dop': s['dop'],
                            'fix': s['fix'],
                            'alt_sys': gpsa if gpsa else 'MSLV',
                        })

                # GPS5 (Hero5/6/7) — 仅在该 sample 中没有 GPS9 时使用
                if not sample_has_gps9:
                    gps5_result = extract_gps5(stream)
                    if gps5_result:
                        stmp, gpsu, gpsf, gpsp, scal, samples = gps5_result
                        # GPS5 没有 STMP，用 sample 的时间戳
                        stmp_ms = stmp / 1000.0 if stmp > 0 else sample_times_ms[si]
                        delta = stbl_info['sample_deltas'][min(si, len(stbl_info['sample_deltas']) - 1)]
                        interval_ms = delta * 1000.0 / timescale
                        n = len(samples)
                        # 时间基准来自 GPSU
                        gpsu_dt = gpsu_to_datetime(gpsu)
                        for i, s in enumerate(samples):
                            cts = stmp_ms + (i / n) * interval_ms
                            # 每个样本的时间按 GPSU + 均匀插值
                            if gpsu_dt:
                                sample_dt = gpsu_dt + datetime.timedelta(
                                    milliseconds=(i / n) * interval_ms)
                                ms = int(sample_dt.microsecond / 1000)
                                date_str = sample_dt.strftime('%Y-%m-%dT%H:%M:%S.') + f"{ms:03d}Z"
                                if gps_time_ref_cts is None:
                                    gps_time_ref_cts = cts
                                    gps_time_ref_epoch = sample_dt
                            else:
                                date_str = ''
                            all_gps_rows.append({
                                'cts': cts,
                                'date': date_str,
                                'lat': s['lat'],
                                'lon': s['lon'],
                                'alt': s['alt'],
                                'speed_2d': s['speed_2d'],
                                'speed_3d': s['speed_3d'],
                                'days': 0,
                                'secs': 0,
                                'dop': gpsp / 100.0,
                                'fix': gpsf,
                                'alt_sys': 'MSLV',
                            })

    # 写入 GPS CSV
    print(f"  GPS9 数据: {len(all_gps_rows)} 条记录")
    with open(gps_csv_path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['cts', 'date', 'GPS (Lat.) [deg]', 'GPS (Long.) [deg]',
                         'GPS (Alt.) [m]', 'GPS (2D) [m/s]', 'GPS (3D) [m/s]',
                         'GPS (days) [deg]', 'GPS (secs) [s]', 'GPS (DOP) [deg]',
                         'GPS (fix) [deg]', 'altitude system'])
        for row in all_gps_rows:
            writer.writerow([
                row['cts'], row['date'], row['lat'], row['lon'],
                row['alt'], row['speed_2d'], row['speed_3d'],
                row['days'], row['secs'], row['dop'], row['fix'],
                row['alt_sys'],
            ])
    print(f"  -> {gps_csv_path}")

    # 用 GPS 参考时间为 ACCL 回填 date
    if gps_time_ref_cts is not None and gps_time_ref_epoch is not None:
        for row in all_accl_rows:
            dt = gps_time_ref_epoch + datetime.timedelta(
                milliseconds=row['cts'] - gps_time_ref_cts)
            ms = int(dt.microsecond / 1000)
            row['date'] = dt.strftime('%Y-%m-%dT%H:%M:%S.') + f"{ms:03d}Z"
    else:
        for row in all_accl_rows:
            row['date'] = ''

    # 写入 ACCL CSV
    print(f"  ACCL 数据: {len(all_accl_rows)} 条记录")
    with open(accl_csv_path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['cts', 'date', 'Accelerometer [m/s\u00b2]', '1', '2', 'temperature [\u00b0C]'])
        for row in all_accl_rows:
            writer.writerow([
                row['cts'], row['date'], row['ax'], row['ay'], row['az'], row['temp'],
            ])
    print(f"  -> {accl_csv_path}")

    return gps_csv_path, accl_csv_path


if __name__ == '__main__':
    import sys
    if len(sys.argv) < 2:
        print("用法: python gpmf_extract.py <GoPro视频.MP4> [输出目录]")
        sys.exit(1)
    mp4 = sys.argv[1]
    out_dir = sys.argv[2] if len(sys.argv) >= 3 else os.path.join(os.path.dirname(os.path.abspath(mp4)), 'output')
    gps_csv, accl_csv = extract_from_mp4(mp4, out_dir)
    print(f"\n提取完成:")
    print(f"  GPS:  {gps_csv}")
    print(f"  ACCL: {accl_csv}")
