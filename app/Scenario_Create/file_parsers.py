# ===================== STK卫星通信场景创建 - 文件解析模块 =====================
# 项目：卫星通信STK场景创建系统
# 职责：解析各类输入文件（CSV、TXT等）
# 编码：UTF-8

import csv
import math
import os
import re
import shutil
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path


@contextmanager
def stk_tle_import_path(tle_file):
    """STK 11 无法可靠读取 UTF-8 BOM；只为这类文件生成无 BOM 临时副本。"""
    path = Path(tle_file).resolve()
    with path.open("rb") as stream:
        has_bom = stream.read(3) == b"\xef\xbb\xbf"
    if not has_bom:
        yield str(path)
        return
    with tempfile.TemporaryDirectory(prefix="stk_tle_") as directory:
        import_path = Path(directory) / "satellite.tle"
        import_path.write_text(path.read_text(encoding="utf-8-sig"), encoding="utf-8")
        yield str(import_path)


def read_single_satellite_tle(tle_file):
    """读取一颗卫星的一组标准 TLE（两行，或含名称的三行），并校验内容。"""
    path = Path(tle_file)
    with path.open("r", encoding="utf-8-sig") as stream:
        lines = [line.rstrip() for line in stream if line.strip()]
    if len(lines) == 3 and not lines[0].startswith(("1 ", "2 ")):
        lines = lines[1:]
    if len(lines) != 2:
        raise ValueError(f"{path}：每份文件必须只含一颗卫星的一组 TLE（两行或含名称的三行）。")

    for index, line in enumerate(lines, start=1):
        if len(line) != 69 or not line.startswith(f"{index} "):
            raise ValueError(f"{path}：TLE 第 {index} 行必须为 69 列，且以 '{index} ' 开头。")
        blank_columns = (1, 8, 17, 32, 43, 52, 61, 63) if index == 1 else (1, 7, 16, 25, 33, 42, 51)
        if not re.fullmatch(r"[0-9A-Z .+\-]{69}", line) or any(line[column] != " " for column in blank_columns):
            raise ValueError(f"{path}：TLE 第 {index} 行存在非法字符或列错位。")
        checksum = sum(int(char) if char.isdigit() else 1 if char == "-" else 0
                       for char in line[:68]) % 10
        if not line[68].isdigit() or checksum != int(line[68]):
            raise ValueError(f"{path}：TLE 第 {index} 行校验和错误。")

    line1, line2 = lines
    catalog_number = line1[2:7].strip()
    if not re.fullmatch(r"(?:[0-9]{1,5}|[A-HJ-NP-Z][0-9]{4})", catalog_number):
        raise ValueError(f"{path}：卫星目录编号无效。")
    catalog_number = catalog_number.zfill(5)
    if catalog_number != line2[2:7].strip().zfill(5):
        raise ValueError(f"{path}：TLE 两行卫星目录编号不一致。")

    try:
        if not re.fullmatch(r"[0-9]{2}[0-9]{3}\.[0-9]{8}", line1[18:32]):
            raise ValueError("历元格式错误")
        year = int(line1[18:20])
        year += 2000 if year < 57 else 1900
        epoch_day = float(line1[20:32])
        days_in_year = (datetime(year + 1, 1, 1) - datetime(year, 1, 1)).days
        if not 0 <= epoch_day < days_in_year + 1:
            raise ValueError("历元年积日超出范围")
        epoch = datetime(year, 1, 1) + timedelta(days=epoch_day - 1)
        if not re.fullmatch(r"[ +\-0]\.[0-9]{8}", line1[33:43]):
            raise ValueError("平均运动一阶导数格式错误")
        for field in (line1[44:52], line1[53:61]):
            if field.strip() and not re.fullmatch(r"[ +\-][0-9]{5}[ +\-][ 0-9]", field):
                raise ValueError("平均运动二阶导数或 B* 格式错误")
        if not re.fullmatch(r"[ 0-9]", line1[62:63]) or not re.fullmatch(r"[ 0-9]{3}[0-9]", line1[64:68]):
            raise ValueError("星历类型或元素集编号格式错误")
        if not re.fullmatch(r"[0-9]{7}", line2[26:33]):
            raise ValueError("偏心率格式错误")
        for start, end in ((8, 16), (17, 25), (34, 42), (43, 51)):
            if not re.fullmatch(r"[ 0-9]{3}\.[0-9]{4}", line2[start:end]):
                raise ValueError("轨道角度格式错误")
        if not re.fullmatch(r"[ 0-9]{2}\.[0-9]{8}", line2[52:63]):
            raise ValueError("平均运动格式错误")
        if not re.fullmatch(r"[ 0-9]{4}[0-9]", line2[63:68]):
            raise ValueError("历元圈数格式错误")
        inclination = float(line2[8:16])
        angles = [float(line2[start:end]) for start, end in ((17, 25), (34, 42), (43, 51))]
        mean_motion = float(line2[52:63])
        int(line2[63:68])
        if not 0 <= inclination <= 180 or any(not 0 <= angle <= 360 for angle in angles):
            raise ValueError("轨道角度超出范围")
        if not math.isfinite(mean_motion) or not 0 < mean_motion <= 17:
            raise ValueError("平均运动必须在 (0, 17] 圈/天范围内")
    except (ValueError, OverflowError) as exc:
        raise ValueError(f"{path}：TLE 轨道字段无效（{exc}）。") from exc

    return {"catalog_number": catalog_number, "epoch": epoch, "line1": line1, "line2": line2}


# ===================== 1. 地面站/终端经纬度CSV解析 =====================

def load_ground_positions_from_csv(csv_file):
    """
    从CSV文件加载地面站/终端位置信息
    
    CSV格式：第一列序号(id)，第二列经度(longitude)，第三列纬度(latitude)
    
    参数:
        csv_file: CSV文件路径
    
    返回:
        List[(lon, lat)] 经纬度列表，每个元素为 (经度, 纬度) 元组
    
    异常:
        FileNotFoundError: 文件不存在
        ValueError: 文件格式错误
    """
    # CSV format required by scene creation:
    # id, longitude, latitude, altitude_km
    if not os.path.exists(csv_file):
        raise FileNotFoundError(f"位置文件不存在: {csv_file}")
    
    positions = []

    with open(csv_file, 'r', encoding='utf-8-sig') as f:
        reader = csv.reader(f)

        for line_no, row in enumerate(reader, start=1):
            if not row or all(not str(cell).strip() for cell in row):
                continue

            if len(row) < 4:
                raise ValueError(
                    f"{csv_file} line {line_no}: expected 4 columns "
                    f"(id, longitude, latitude, altitude_km), got {len(row)}"
                )

            try:
                lon = float(row[1])
                lat = float(row[2])
                alt_km = float(row[3])
            except ValueError:
                # Allow one header row, but fail fast on malformed data rows.
                if line_no == 1:
                    continue
                raise ValueError(
                    f"{csv_file} line {line_no}: invalid longitude, "
                    f"latitude, or altitude_km value"
                )

            positions.append((lon, lat, alt_km))

    if not positions:
        raise ValueError(f"{csv_file}: no valid ground position rows found")

    return positions


# ===================== 2. 飞行终端17列轨迹CSV -> STK e 轨迹文件 =====================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

FLYING_TERMINAL_TRAJECTORY_CSV_DIR = (
    Path("Input_Files") / "Terminal" / "Flying_Terminal" / "Trajectory"
)
FLYING_TERMINAL_EPHEMERIS_OUTPUT_DIR = (
    Path("Input_Files")
    / "Terminal"
    / "Flying_Terminal"
    / "Flying_Terminal_Ephemeris"
)

# 17列CSV，以下为0基列号：
# 第1列：时间，单位s；第2列：高度，单位m；第15列：纬度；第16列：经度。
TRAJECTORY_TIME_COL = 0
TRAJECTORY_ALTITUDE_M_COL = 1
TRAJECTORY_LATITUDE_COL = 14
TRAJECTORY_LONGITUDE_COL = 15
TRAJECTORY_MIN_COLUMNS = 17


def resolve_project_path(path):
    path = Path(path)
    if path.is_absolute():
        return path
    return PROJECT_ROOT / path


def clear_output_directory(output_dir):
    """
    清空并重建输出目录。

    该函数用于CSV转e、后续CSV转a等批量生成流程，避免旧输出文件残留。
    """
    output_dir_abs = resolve_project_path(output_dir)

    if output_dir_abs.exists():
        for item in output_dir_abs.iterdir():
            if item.is_dir():
                shutil.rmtree(item)
            else:
                item.unlink()
    else:
        output_dir_abs.mkdir(parents=True, exist_ok=True)

    return output_dir_abs


def get_scenario_epoch_from_config():
    if str(PROJECT_ROOT) not in sys.path:
        sys.path.insert(0, str(PROJECT_ROOT))

    from Config.scenario_config import SCENARIO_CONFIG

    return SCENARIO_CONFIG["start_time"]


def natural_sort_key(path):
    parts = []
    current = ""

    for char in Path(path).stem:
        if char.isdigit():
            if current and not current[-1].isdigit():
                parts.append(current)
                current = ""
        else:
            if current and current[-1].isdigit():
                parts.append(int(current))
                current = ""
        current += char

    if current:
        parts.append(int(current) if current.isdigit() else current)

    return parts


def iter_flying_terminal_trajectory_csv_files(csv_dir=FLYING_TERMINAL_TRAJECTORY_CSV_DIR):
    csv_dir = resolve_project_path(csv_dir)
    return sorted(csv_dir.glob("*.csv"), key=natural_sort_key)


def parse_float(value, csv_file, line_no, field_name):
    try:
        return float(str(value).strip())
    except Exception as exc:
        raise ValueError(
            f"{csv_file} line {line_no}: invalid {field_name} value {value!r}"
        ) from exc


def read_flying_terminal_trajectory_csv(csv_file):
    """
    读取17列飞行终端轨迹CSV，返回STK EphemerisLLATimePos需要的数据。

    返回:
        list[(time_sec, latitude_deg, longitude_deg, altitude_m)]
    """
    csv_file = resolve_project_path(csv_file)
    data = []

    with csv_file.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)

        for line_no, row in enumerate(reader, start=1):
            if not row or all(not cell.strip() for cell in row):
                continue

            if line_no == 1:
                try:
                    float(row[TRAJECTORY_TIME_COL])
                except Exception:
                    continue

            if len(row) < TRAJECTORY_MIN_COLUMNS:
                raise ValueError(
                    f"{csv_file} line {line_no}: expected at least "
                    f"{TRAJECTORY_MIN_COLUMNS} columns, got {len(row)}"
                )

            time_sec = parse_float(row[TRAJECTORY_TIME_COL], csv_file, line_no, "time")
            altitude_m = parse_float(
                row[TRAJECTORY_ALTITUDE_M_COL], csv_file, line_no, "altitude_m"
            )
            latitude_deg = parse_float(
                row[TRAJECTORY_LATITUDE_COL], csv_file, line_no, "latitude"
            )
            longitude_deg = parse_float(
                row[TRAJECTORY_LONGITUDE_COL], csv_file, line_no, "longitude"
            )

            data.append((time_sec, latitude_deg, longitude_deg, altitude_m))

    if not data:
        raise ValueError(f"{csv_file}: no valid trajectory rows found")

    return data


def write_ephemeris_file(ephem_file, data, scenario_epoch=None):
    """
    写出STK .e星历文件，格式为EphemerisLLATimePos。
    """
    ephem_file = resolve_project_path(ephem_file)
    if scenario_epoch is None:
        scenario_epoch = get_scenario_epoch_from_config()

    ephem_file.parent.mkdir(parents=True, exist_ok=True)

    with ephem_file.open("w", encoding="utf-8", newline="\n") as f:
        f.write("stk.v.11.0\n\n")
        f.write("BEGIN Ephemeris\n\n")
        f.write(f"NumberOfEphemerisPoints {len(data)}\n\n")
        f.write(f"ScenarioEpoch {scenario_epoch}\n\n")
        f.write("InterpolationMethod Lagrange\n")
        f.write("InterpolationOrder 5\n\n")
        f.write("EphemerisLLATimePos\n\n")

        for time_sec, latitude_deg, longitude_deg, altitude_m in data:
            f.write(
                f"{time_sec:.3f} "
                f"{latitude_deg:.8f} "
                f"{longitude_deg:.8f} "
                f"{altitude_m:.3f}\n"
            )

        f.write("\nEND Ephemeris\n")


def convert_trajectory_csv_to_ephemeris(csv_file, ephem_file, scenario_epoch=None):
    data = read_flying_terminal_trajectory_csv(csv_file)
    write_ephemeris_file(ephem_file, data, scenario_epoch=scenario_epoch)
    return len(data)


def convert_all_flying_terminal_csv_to_ephemeris(
    csv_dir=FLYING_TERMINAL_TRAJECTORY_CSV_DIR,
    ephem_dir=FLYING_TERMINAL_EPHEMERIS_OUTPUT_DIR,
    scenario_epoch=None,
):
    csv_dir_abs = resolve_project_path(csv_dir)
    ephem_dir_abs = resolve_project_path(ephem_dir)

    if scenario_epoch is None:
        scenario_epoch = get_scenario_epoch_from_config()

    if not csv_dir_abs.exists():
        print(f"[ERROR] Input directory does not exist: {csv_dir}")
        return False

    csv_files = iter_flying_terminal_trajectory_csv_files(csv_dir)
    if not csv_files:
        print(f"[WARN] No CSV files found in: {csv_dir}")
        return False

    ephem_dir_abs = clear_output_directory(ephem_dir)

    print(f"[INFO] Input CSV directory: {csv_dir}")
    print(f"[INFO] Output ephemeris directory: {ephem_dir}")
    print(f"[INFO] Cleared output directory: {ephem_dir}")
    print(f"[INFO] Scenario epoch: {scenario_epoch}")
    print(f"[INFO] Found {len(csv_files)} CSV files to convert.")

    success_count = 0
    fail_count = 0

    for csv_file_abs in csv_files:
        ephem_file_abs = ephem_dir_abs / f"{csv_file_abs.stem}.e"

        try:
            point_count = convert_trajectory_csv_to_ephemeris(
                csv_file_abs,
                ephem_file_abs,
                scenario_epoch=scenario_epoch,
            )
            success_count += 1
            print(f"[OK] {csv_file_abs.name} -> {ephem_file_abs.name} ({point_count} points)")
        except Exception as exc:
            fail_count += 1
            print(f"[FAIL] {csv_file_abs.name}: {exc}")

    print()
    print(f"[DONE] Converted {success_count} files, failed {fail_count} files.")
    return fail_count == 0


# ===================== 3. 飞行终端17列轨迹CSV -> STK A 姿态文件 =====================

def load_terminal_attitude(attitude_file):
    """
    从文件加载终端姿态数据（未来实现）

    参数:
        attitude_file: 姿态文件路径

    返回:
        待定义
    """
    pass


def main():
    return convert_all_flying_terminal_csv_to_ephemeris()


if __name__ == "__main__":
    raise SystemExit(0 if main() else 1)
