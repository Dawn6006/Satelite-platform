"""将 17 列 CSV 弹道转换为 STK Missile 可导入的 .e 和 .a 文件。

输入 CSV 的 17 列依次为：
    T,H,X,Y,Z,Vx,Vy,Vz,DVx,DVy,DVz,phi,psi,gamma,B,lambda,A
    T      时间(s)
    H      高度(m) = 发射系 Y
    X,Y,Z  发射坐标系位置(m)
    Vx..   速度(m/s)，DVx.. 加速度(m/s^2)  —— 当前 .e 不直接写入
    phi    弹体相对发射系俯仰角(deg)
    psi    弹体相对发射系偏航角(deg)
    gamma  弹体相对发射系滚动角(deg)
    B      发射点纬度(deg)，lambda 发射点经度(deg)
    A      发射方位角(deg，正北为 0，向东顺时针增加)

姿态角采用与原 7 列工具一致的动轴内禀 Z-Y-X 顺序：
    phi 绕 Z，psi 绕新的 Y，gamma 绕新的 X。
目标机体系为 +X 向前、+Y 向上、+Z 向右；生成的 .a 文件直接将
STK Body 定义为这个目标机体系，不附加旧 STK Body 轴映射。

每个 CSV 的发射点参数严格取自第一条数据：第2列 H 是 WGS84 椭球高，
第15列 B 是纬度，第16列 lambda 是经度，第17列 A 是发射方位角。
ScenarioEpoch 严格读取 Config/scenario_config.py 中的场景开始时间。

本脚本扫描 Input_Files/Terminal/Flying_Terminal/Trajectory 下全部 CSV，并把同名
.e/.a 分别写入
Flying_Terminal_Ephemeris 和 Flying_Terminal_Attitude 目录。每次写入前清空三个目标目录。
"""

from __future__ import annotations

import math
import os
import re
import shutil
import sys
import uuid
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from runpy import run_path
from typing import Sequence

import numpy as np


PROJECT_DIR = Path(__file__).resolve().parents[1]
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from Config.scenario_config import SCENARIO_CONFIG

# ── 常量（与原脚本一致）────────────────────────────────────────────
WGS84_A_M = 6378137.0
WGS84_F = 1.0 / 298.257223563
WGS84_E2 = WGS84_F * (2.0 - WGS84_F)

_MONTHS = {
    "jan": (1, "Jan"), "feb": (2, "Feb"), "mar": (3, "Mar"),
    "apr": (4, "Apr"), "may": (5, "May"), "jun": (6, "Jun"),
    "jul": (7, "Jul"), "aug": (8, "Aug"), "sep": (9, "Sep"),
    "oct": (10, "Oct"), "nov": (11, "Nov"), "dec": (12, "Dec"),
}

EXPECTED_HEADER = [
    "T", "H", "X", "Y", "Z",
    "Vx", "Vy", "Vz",
    "DVx", "DVy", "DVz",
    "phi", "psi", "gamma",
    "B", "lambda", "A",
]

SOURCE_CSV_DIR = (
    Path("Input_Files") / "Terminal" / "Flying_Terminal" / "Trajectory"
)
EPHEMERIS_OUTPUT_DIR = (
    Path("Input_Files") / "Terminal" / "Flying_Terminal" / "Flying_Terminal_Ephemeris"
)
ATTITUDE_OUTPUT_DIR = (
    Path("Input_Files") / "Terminal" / "Flying_Terminal" / "Flying_Terminal_Attitude"
)


# ── 数据结构 ───────────────────────────────────────────────────────
@dataclass(frozen=True)
class ConvertedSamples:
    times_s: np.ndarray
    fixed_positions_m: np.ndarray
    stk_quaternions: np.ndarray


@dataclass(frozen=True)
class CsvTrack:
    name: str
    times_s: np.ndarray        # (N,)
    positions_l: np.ndarray    # (N,3) 发射系 x,y,z
    euler_deg: np.ndarray      # (N,3) phi,psi,gamma
    launch_altitude_m: float
    launch_lat_deg: float
    launch_lon_deg: float
    launch_az_deg: float


# ── 坐标变换（与原脚本一致）────────────────────────────────────────
def llh_to_ecef_coordinate(longitude_deg, latitude_deg, altitude_m):
    values = (longitude_deg, latitude_deg, altitude_m)
    if not all(math.isfinite(float(v)) for v in values):
        raise ValueError("经度、纬度和高度必须是有限数")
    if not -180.0 <= longitude_deg <= 180.0:
        raise ValueError("经度必须在 -180 到 180 度之间")
    if not -90.0 <= latitude_deg <= 90.0:
        raise ValueError("纬度必须在 -90 到 90 度之间")
    lon_rad = math.radians(longitude_deg)
    lat_rad = math.radians(latitude_deg)
    sin_lat = math.sin(lat_rad)
    cos_lat = math.cos(lat_rad)
    radius_n = WGS84_A_M / math.sqrt(1.0 - WGS84_E2 * sin_lat * sin_lat)
    return np.array([
        (radius_n + altitude_m) * cos_lat * math.cos(lon_rad),
        (radius_n + altitude_m) * cos_lat * math.sin(lon_rad),
        (radius_n * (1.0 - WGS84_E2) + altitude_m) * sin_lat,
    ], dtype=float)


def launch_axes_in_ecef(launch_longitude_deg, launch_latitude_deg, launch_azimuth_deg):
    if not all(math.isfinite(float(v)) for v in
               (launch_longitude_deg, launch_latitude_deg, launch_azimuth_deg)):
        raise ValueError("经度、纬度和发射方位角必须是有限数")
    if not -180.0 <= launch_longitude_deg <= 180.0:
        raise ValueError("经度必须在 -180 到 180 度之间")
    if not -90.0 <= launch_latitude_deg <= 90.0:
        raise ValueError("纬度必须在 -90 到 90 度之间")
    lon_rad = math.radians(launch_longitude_deg)
    lat_rad = math.radians(launch_latitude_deg)
    az_rad = math.radians(launch_azimuth_deg)
    east = np.array([-math.sin(lon_rad), math.cos(lon_rad), 0.0], dtype=float)
    north = np.array([
        -math.sin(lat_rad) * math.cos(lon_rad),
        -math.sin(lat_rad) * math.sin(lon_rad),
        math.cos(lat_rad),
    ], dtype=float)
    up = np.array([
        math.cos(lat_rad) * math.cos(lon_rad),
        math.cos(lat_rad) * math.sin(lon_rad),
        math.sin(lat_rad),
    ], dtype=float)
    launch_x = math.cos(az_rad) * north + math.sin(az_rad) * east
    launch_y = up
    launch_z = np.cross(launch_x, launch_y)
    axes = np.array([launch_x, launch_y, launch_z], dtype=float)
    if not np.allclose(axes @ axes.T, np.eye(3), atol=1e-12, rtol=0.0):
        raise ValueError("无法构造正交的发射坐标系")
    if not math.isclose(float(np.linalg.det(axes)), 1.0, abs_tol=1e-12):
        raise ValueError("发射坐标系不是右手坐标系")
    return axes


# ── 姿态变换（与原脚本一致）────────────────────────────────────────
def _rotation_x(angle_rad):
    c, s = math.cos(angle_rad), math.sin(angle_rad)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]], dtype=float)


def _rotation_y(angle_rad):
    c, s = math.cos(angle_rad), math.sin(angle_rad)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]], dtype=float)


def _rotation_z(angle_rad):
    c, s = math.cos(angle_rad), math.sin(angle_rad)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], dtype=float)


def target_body_from_launch_dcm(fi_deg, ps_deg, gm_deg):
    angles = (fi_deg, ps_deg, gm_deg)
    if not all(math.isfinite(float(v)) for v in angles):
        raise ValueError("姿态角必须是有限数")
    fi_rad, ps_rad, gm_rad = map(math.radians, angles)
    launch_from_target = _rotation_z(fi_rad) @ _rotation_y(ps_rad) @ _rotation_x(gm_rad)
    return launch_from_target.T


def dcm_ref_to_body_to_stk_quaternion(dcm_ref_to_body):
    dcm = np.asarray(dcm_ref_to_body, dtype=float)
    if dcm.shape != (3, 3):
        raise ValueError("方向余弦矩阵必须是 3x3")
    if not np.all(np.isfinite(dcm)):
        raise ValueError("方向余弦矩阵包含非有限数")
    if not np.allclose(dcm @ dcm.T, np.eye(3), atol=1e-9, rtol=0.0):
        raise ValueError("方向余弦矩阵不正交")
    if not math.isclose(float(np.linalg.det(dcm)), 1.0, abs_tol=1e-9):
        raise ValueError("方向余弦矩阵的行列式不为 +1")
    trace = float(np.trace(dcm))
    if trace > 0.0:
        scale = math.sqrt(trace + 1.0) * 2.0
        w = 0.25 * scale
        x = (dcm[2, 1] - dcm[1, 2]) / scale
        y = (dcm[0, 2] - dcm[2, 0]) / scale
        z = (dcm[1, 0] - dcm[0, 1]) / scale
    elif dcm[0, 0] > dcm[1, 1] and dcm[0, 0] > dcm[2, 2]:
        scale = math.sqrt(1.0 + dcm[0, 0] - dcm[1, 1] - dcm[2, 2]) * 2.0
        w = (dcm[2, 1] - dcm[1, 2]) / scale
        x = 0.25 * scale
        y = (dcm[0, 1] + dcm[1, 0]) / scale
        z = (dcm[0, 2] + dcm[2, 0]) / scale
    elif dcm[1, 1] > dcm[2, 2]:
        scale = math.sqrt(1.0 + dcm[1, 1] - dcm[0, 0] - dcm[2, 2]) * 2.0
        w = (dcm[0, 2] - dcm[2, 0]) / scale
        x = (dcm[0, 1] + dcm[1, 0]) / scale
        y = 0.25 * scale
        z = (dcm[1, 2] + dcm[2, 1]) / scale
    else:
        scale = math.sqrt(1.0 + dcm[2, 2] - dcm[0, 0] - dcm[1, 1]) * 2.0
        w = (dcm[1, 0] - dcm[0, 1]) / scale
        x = (dcm[0, 2] + dcm[2, 0]) / scale
        y = (dcm[1, 2] + dcm[2, 1]) / scale
        z = 0.25 * scale
    quaternion = np.array([-x, -y, -z, w], dtype=float)
    norm = float(np.linalg.norm(quaternion))
    if not math.isfinite(norm) or norm <= 0.0:
        raise ValueError("无法从方向余弦矩阵构造有效四元数")
    quaternion /= norm
    if quaternion[3] < 0.0:
        quaternion = -quaternion
    return quaternion


# ── 核心转换 ───────────────────────────────────────────────────────
def convert_track(track: CsvTrack) -> ConvertedSamples:
    """把 17 列 CSV 解析出的轨迹转为 Fixed 位置 + STK 姿态四元数。"""
    data_pos = track.positions_l
    data_ang = track.euler_deg
    n = len(track.times_s)
    if n < 2:
        raise ValueError("至少需要 2 个样本")
    if not np.all(np.isfinite(data_pos)) or not np.all(np.isfinite(data_ang)):
        raise ValueError("位置或姿态中包含非有限数")
    if np.any(np.diff(track.times_s) <= 0.0):
        raise ValueError("样本时间必须严格递增")

    launch_from_fixed = launch_axes_in_ecef(
        track.launch_lon_deg, track.launch_lat_deg, track.launch_az_deg
    )
    origin_fixed = llh_to_ecef_coordinate(
        track.launch_lon_deg, track.launch_lat_deg, track.launch_altitude_m
    )

    fixed_positions = np.empty((n, 3), dtype=float)
    quaternions = np.empty((n, 4), dtype=float)
    previous_quaternion = None

    for i in range(n):
        fixed_positions[i] = origin_fixed + launch_from_fixed.T @ data_pos[i]
        target_from_launch = target_body_from_launch_dcm(*data_ang[i])
        # 与参考项目一致：STK Body 与目标机体系重合，不附加固定轴映射。
        target_body_from_fixed = target_from_launch @ launch_from_fixed
        quaternion = dcm_ref_to_body_to_stk_quaternion(target_body_from_fixed)
        if previous_quaternion is not None and float(np.dot(previous_quaternion, quaternion)) < 0.0:
            quaternion = -quaternion
        quaternions[i] = quaternion
        previous_quaternion = quaternion

    return ConvertedSamples(
        times_s=track.times_s.copy(),
        fixed_positions_m=fixed_positions,
        stk_quaternions=quaternions,
    )


# ── 17 列 CSV 读取 ─────────────────────────────────────────────────
def _is_expected_header(tokens):
    if len(tokens) != 17:
        return False
    norm = [t.strip().lower() for t in tokens]
    expected = [h.lower() for h in EXPECTED_HEADER]
    # 第9~11列兼容 Dx/Dy/Dz 与 DVx/DVy/DVz 两种表头写法。
    aliases = ({"dx", "dvx"}, {"dy", "dvy"}, {"dz", "dvz"})
    if any(norm[index] not in aliases[index - 8] for index in range(8, 11)):
        return False
    norm[8:11] = expected[8:11]
    return norm == expected


def read_17col_csv(path: str | Path) -> CsvTrack:
    """读取并校验 17 列 CSV，返回 CsvTrack。

    发射点 WGS84 椭球高、纬度、经度和发射方位角严格取首行 H/B/lambda/A。
    """
    input_path = Path(path)
    if not input_path.is_file():
        raise FileNotFoundError(f"输入文件不存在：{input_path}")

    try:
        text = input_path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError(f"输入文件不是有效的 UTF-8 文本：{input_path}") from exc

    rows: list[list[float]] = []
    line_numbers: list[int] = []

    for line_number, raw_line in enumerate(text.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        tokens = [t.strip() for t in stripped.split(",")]
        if line_number == 1 and _is_expected_header(tokens):
            continue
        if len(tokens) != 17:
            raise ValueError(
                f"输入文件第 {line_number} 行应恰好有 17 列，实际有 {len(tokens)} 列"
            )
        try:
            row = [float(t) for t in tokens]
        except ValueError as exc:
            raise ValueError(f"输入文件第 {line_number} 行包含无法解析的数值") from exc
        if not all(math.isfinite(v) for v in row):
            raise ValueError(f"输入文件第 {line_number} 行包含 NaN 或无穷大")
        rows.append(row)
        line_numbers.append(line_number)

    if len(rows) < 2:
        raise ValueError("输入文件至少需要 2 个有效数据点")

    arr = np.asarray(rows, dtype=float)
    for i in range(1, len(arr)):
        if arr[i, 0] <= arr[i - 1, 0]:
            raise ValueError(
                "时间必须严格递增：第 %d 行 %.16g 不大于第 %d 行 %.16g"
                % (line_numbers[i], arr[i, 0], line_numbers[i - 1], arr[i - 1, 0])
            )

    times = arr[:, 0]
    positions = arr[:, 2:5]          # X, Y, Z
    euler = arr[:, 11:14]            # phi, psi, gamma
    # CSV列号按从1开始计数：H=2、B=15、lambda=16、A=17。
    altitude0 = float(arr[0, 1])
    lat0 = float(arr[0, 14])
    lon0 = float(arr[0, 15])
    az_deg = float(arr[0, 16])
    if not -90.0 <= lat0 <= 90.0:
        raise ValueError(f"首行 B 纬度超出 -90~90 度：{lat0}")
    if not -180.0 <= lon0 <= 180.0:
        raise ValueError(f"首行 lambda 经度超出 -180~180 度：{lon0}")
    if not 0.0 <= az_deg <= 360.0:
        raise ValueError(f"首行 A 发射方位角超出 0~360 度：{az_deg}")

    return CsvTrack(
        name=input_path.stem,
        times_s=times,
        positions_l=positions,
        euler_deg=euler,
        launch_altitude_m=altitude0,
        launch_lat_deg=lat0,
        launch_lon_deg=lon0,
        launch_az_deg=az_deg,
    )


# ── ScenarioEpoch ──────────────────────────────────────────────────
def parse_scenario_epoch(value: str) -> str:
    pattern = re.compile(
        r"^\s*(\d{1,2})\s+([A-Za-z]{3})\s+(\d{4})\s+"
        r"(\d{1,2}):(\d{2}):(\d{2})(?:\.(\d{1,9}))?(?:\s+UTCG)?\s*$",
        re.IGNORECASE,
    )
    match = pattern.match(value)
    if match is None:
        raise ValueError("ScenarioEpoch 格式错误，应类似：25 Jun 2026 00:00:00.000")
    day_text, month_text, year_text, h, m, s, frac = match.groups()
    month_info = _MONTHS.get(month_text.lower())
    if month_info is None:
        raise ValueError("ScenarioEpoch 的英文月份缩写无效")
    month_number, month_canonical = month_info
    day_number = int(day_text)
    year_number = int(year_text)
    try:
        date(year_number, month_number, day_number)
    except ValueError as exc:
        raise ValueError("ScenarioEpoch 的日期无效") from exc
    if not 0 <= int(h) <= 23:
        raise ValueError("ScenarioEpoch 的小时必须在 00 到 23 之间")
    if not 0 <= int(m) <= 59:
        raise ValueError("ScenarioEpoch 的分钟必须在 00 到 59 之间")
    if not 0 <= int(s) <= 59:
        raise ValueError("ScenarioEpoch 的秒必须在 00 到 59 之间")
    fraction_text = ((frac or "") + "000")[:3]
    return (
        f"{day_number:02d} {month_canonical} {year_number:04d} "
        f"{int(h):02d}:{int(m):02d}:{int(s):02d}.{fraction_text}"
    )


# ── .e / .a 文本构造（与原脚本一致）────────────────────────────────
def build_ephemeris_text(converted: ConvertedSamples, scenario_epoch: str) -> str:
    epoch = parse_scenario_epoch(scenario_epoch)
    count = len(converted.times_s)
    if count < 2:
        raise ValueError("Ephemeris 至少需要 2 个点")
    interpolation_order = min(5, count - 1)
    lines = [
        "stk.v.11.0", "",
        "BEGIN Ephemeris", "",
        f"    NumberOfEphemerisPoints {count}",
        f"    ScenarioEpoch {epoch}",
        "    InterpolationMethod Lagrange",
        f"    InterpolationOrder {interpolation_order}",
        "    CentralBody Earth",
        "    CoordinateSystem Fixed",
        "    DistanceUnit Meters", "",
        "    EphemerisTimePos", "",
    ]
    for t_s, pos in zip(converted.times_s, converted.fixed_positions_m):
        lines.append(" %.16e %.16e %.16e %.16e" % (t_s, pos[0], pos[1], pos[2]))
    lines.extend(["", "END Ephemeris", ""])
    return "\n".join(lines)


def build_attitude_text(converted: ConvertedSamples, scenario_epoch: str) -> str:
    epoch = parse_scenario_epoch(scenario_epoch)
    count = len(converted.times_s)
    if count < 2:
        raise ValueError("Attitude 至少需要 2 个点")
    lines = [
        "stk.v.11.0", "",
        "BEGIN Attitude", "",
        f"    NumberOfAttitudePoints {count}",
        "    BlockingFactor 20",
        "    InterpolationMethod Lagrange",
        "    InterpolationOrder 1",
        "    CentralBody Earth",
        f"    ScenarioEpoch {epoch}",
        "    CoordinateAxes Fixed", "",
        "    AttitudeTimeQuaternions", "",
    ]
    for t_s, q in zip(converted.times_s, converted.stk_quaternions):
        lines.append(" %.16e %.16e %.16e %.16e %.16e" % (t_s, q[0], q[1], q[2], q[3]))
    lines.extend(["", "END Attitude", ""])
    return "\n".join(lines)


def write_output_pair(ephemeris_path, attitude_path, ephemeris_text, attitude_text,
                      *, allow_overwrite=False):
    output_e = Path(ephemeris_path)
    output_a = Path(attitude_path)
    if output_e.resolve() == output_a.resolve():
        raise ValueError(".e 和 .a 输出路径不能相同")
    existing = [p for p in (output_e, output_a) if p.exists()]
    if existing and not allow_overwrite:
        raise FileExistsError("输出文件已存在：" + "，".join(str(p) for p in existing))
    output_e.parent.mkdir(parents=True, exist_ok=True)
    output_a.parent.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex
    temp_e = output_e.with_name(f".{output_e.name}.{token}.tmp")
    temp_a = output_a.with_name(f".{output_a.name}.{token}.tmp")
    try:
        with temp_e.open("w", encoding="utf-8", newline="\n") as stream:
            stream.write(ephemeris_text)
            stream.flush()
            os.fsync(stream.fileno())
        with temp_a.open("w", encoding="utf-8", newline="\n") as stream:
            stream.write(attitude_text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_e, output_e)
        os.replace(temp_a, output_a)
    finally:
        for tp in (temp_e, temp_a):
            try:
                tp.unlink()
            except FileNotFoundError:
                pass


def _resolve_project_path(path):
    """将工程相对路径稳定解析到项目根目录。"""
    candidate = Path(path)
    return candidate if candidate.is_absolute() else PROJECT_DIR / candidate


def _clear_directory(directory: Path) -> None:
    """创建并清空一个已明确指定的输出目录。"""
    directory.mkdir(parents=True, exist_ok=True)
    for child_path in directory.iterdir():
        if child_path.is_dir():
            shutil.rmtree(child_path)
        else:
            child_path.unlink()


def convert_all_17col_csv_to_stk(
    csv_dir=SOURCE_CSV_DIR,
    ephemeris_dir=EPHEMERIS_OUTPUT_DIR,
    attitude_dir=ATTITUDE_OUTPUT_DIR,
):
    """读取正式输入目录中的17列CSV并批量转换为 STK .e/.a 文件。

    参数可以传入项目相对路径或绝对路径。返回生成的 ``(e, a)`` 路径对列表；
    任一 CSV 无效时抛出异常，并且不会清理或覆盖原有输出。全部输入校验成功后，
    先清空星历和姿态两个目标目录，再写入本次结果。输入CSV不会被修改。
    """
    input_dir = _resolve_project_path(csv_dir)
    ephemeris_output_dir = _resolve_project_path(ephemeris_dir)
    attitude_output_dir = _resolve_project_path(attitude_dir)

    if not input_dir.is_dir():
        raise FileNotFoundError(f"CSV 输入目录不存在：{input_dir}")
    csv_paths = sorted(input_dir.glob("*.csv"), key=lambda path: path.name.lower())

    if not csv_paths:
        raise FileNotFoundError("没有选择可转换的 CSV 文件")

    output_names = [path.name.lower() for path in csv_paths]
    if len(output_names) != len(set(output_names)):
        raise ValueError("选择的 CSV 中存在同名文件，无法写入同一目标目录")

    config = run_path(str(PROJECT_DIR / "Config" / "scenario_config.py"))
    scenario_epoch = parse_scenario_epoch(config["SCENARIO_CONFIG"]["start_time"])
    prepared = []
    for csv_path in csv_paths:
        track = read_17col_csv(csv_path)
        converted = convert_track(track)
        prepared.append(
            (
                ephemeris_output_dir / f"{track.name}.e",
                attitude_output_dir / f"{track.name}.a",
                build_ephemeris_text(converted, scenario_epoch),
                build_attitude_text(converted, scenario_epoch),
            )
        )

    _clear_directory(ephemeris_output_dir)
    _clear_directory(attitude_output_dir)

    generated_pairs = []
    for ephemeris_path, attitude_path, ephemeris_text, attitude_text in prepared:
        write_output_pair(
            ephemeris_path,
            attitude_path,
            ephemeris_text,
            attitude_text,
            allow_overwrite=True,
        )
        generated_pairs.append((ephemeris_path, attitude_path))
    return generated_pairs


# ── 交互辅助 ───────────────────────────────────────────────────────
def _prompt_float(prompt, field_name, minimum=None, maximum=None, default=None):
    while True:
        raw = input(prompt).strip()
        if not raw and default is not None:
            return default
        try:
            value = float(raw)
        except ValueError:
            print(f"输入无效：{field_name}必须是数字，请重新输入。")
            continue
        if not math.isfinite(value):
            print(f"输入无效：{field_name}必须是有限数，请重新输入。")
            continue
        if minimum is not None and value < minimum:
            print(f"输入无效：{field_name}不能小于 {minimum:g}，请重新输入。")
            continue
        if maximum is not None and value > maximum:
            print(f"输入无效：{field_name}不能大于 {maximum:g}，请重新输入。")
            continue
        return value


def _prompt_epoch(default=None):
    while True:
        hint = f"（默认 {default}）" if default else ""
        raw = input(f"请输入 UTCG ScenarioEpoch{hint}（例如 25 Jun 2026 00:00:00.000）：").strip()
        if not raw and default:
            return parse_scenario_epoch(default)
        try:
            return parse_scenario_epoch(raw)
        except ValueError as exc:
            print(f"输入无效：{exc}，请重新输入。")


def _prompt_yes_no(prompt, *, default=None):
    while True:
        raw = input(prompt).strip().lower()
        if not raw and default is not None:
            return default
        if raw in {"y", "yes", "是"}:
            return True
        if raw in {"n", "no", "否"}:
            return False
        print("请输入 Y 或 N。")


# ── 主入口 ─────────────────────────────────────────────────────────
def main() -> int:
    input_dir = PROJECT_DIR / SOURCE_CSV_DIR
    ephemeris_output_dir = PROJECT_DIR / EPHEMERIS_OUTPUT_DIR
    attitude_output_dir = PROJECT_DIR / ATTITUDE_OUTPUT_DIR

    if not input_dir.is_dir():
        print(f"错误：CSV 输入目录不存在：{SOURCE_CSV_DIR}", file=sys.stderr)
        return 1

    csv_paths = sorted(input_dir.glob("*.csv"), key=lambda path: path.name.lower())
    if not csv_paths:
        print(f"错误：{SOURCE_CSV_DIR} 中没有 CSV 文件。", file=sys.stderr)
        return 1

    # 1. 扫描并严格读取输入目录中的全部 CSV。
    tracks: list[CsvTrack] = []
    failed = False
    for csv_path in csv_paths:
        try:
            track = read_17col_csv(csv_path)
        except (ValueError, FileNotFoundError) as exc:
            print(f"[错误] 读取 {csv_path.name} 失败：{exc}", file=sys.stderr)
            failed = True
            continue
        tracks.append(track)
        print(f"已读取：{csv_path.relative_to(PROJECT_DIR)}")
        print(
            f"  数据点：{len(track.times_s)}；"
            f"时间 {track.times_s[0]:.1f}~{track.times_s[-1]:.1f} s"
        )
        print(
            f"  发射点：纬度 {track.launch_lat_deg:.6f}°，"
            f"经度 {track.launch_lon_deg:.6f}°，"
            f"椭球高 {track.launch_altitude_m:.3f} m，"
            f"方位角 {track.launch_az_deg:.4f}°（均来自首行）"
        )

    if not tracks:
        print(f"错误：{SOURCE_CSV_DIR} 中没有可处理的 CSV 文件。", file=sys.stderr)
        return 1
    if failed:
        print("错误：存在无效 CSV，未清空或写入任何目标目录。", file=sys.stderr)
        return 1

    # 2. Epoch 只允许来自场景配置，不使用人工输入和脚本内默认时间。
    try:
        scenario_epoch = parse_scenario_epoch(SCENARIO_CONFIG["start_time"])
    except (KeyError, TypeError, ValueError) as exc:
        print(f"错误：SCENARIO_CONFIG['start_time'] 无效：{exc}", file=sys.stderr)
        return 1

    print("\n转换参数：")
    print("  各飞行终端发射点 H/B/lambda/A：来自各 CSV 第一条数据")
    print(f"  ScenarioEpoch      ：{scenario_epoch} UTCG（来自 scenario_config.py）")

    # 3. 保留正式输入 CSV，只清空并重新生成同名 .e/.a。
    _clear_directory(ephemeris_output_dir)
    _clear_directory(attitude_output_dir)

    for track in tracks:
        ephemeris_path = ephemeris_output_dir / f"{track.name}.e"
        attitude_path = attitude_output_dir / f"{track.name}.a"
        try:
            converted = convert_track(track)
            ephemeris_text = build_ephemeris_text(converted, scenario_epoch)
            attitude_text = build_attitude_text(converted, scenario_epoch)
            write_output_pair(
                ephemeris_path,
                attitude_path,
                ephemeris_text,
                attitude_text,
                allow_overwrite=True,
            )
            print(f"\n转换成功：{track.name}")
            print(f"  {ephemeris_path.relative_to(PROJECT_DIR)}")
            print(f"  {attitude_path.relative_to(PROJECT_DIR)}")
            print(f"  写入点数：{len(converted.times_s)}")
        except (ValueError, OSError) as exc:
            print(f"[错误] 转换 {track.name} 失败：{exc}", file=sys.stderr)
            failed = True

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
