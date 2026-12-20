"""
下行相控阵增益计算模块。

本模块用于把参考项目 Gain_Calculation 中已经验证正确的下行相控阵增益
计算公式迁移到当前仿真工程。实现时尽量保持参考项目的函数链路、公式顺序
 和变量关系不变，只做以下接口适配：
1. 主函数输入改为当前工程使用的 LLH 字典、姿态字典、相控阵参数字典；
2. LLH 高度输入单位改为米；
3. 下行频率由当前工程外部传入，而不是固定读取参考项目配置文件。

注意：
1. 本模块不依赖当前工程的 Beam、Terminal、AntennaModel 类；
2. 本模块不复用当前工程的 utils/tool.py，避免坐标链路和公式口径漂移；
3. 本模块当前只覆盖下行卫星发射增益和用户接收增益。
"""

import csv
import math
# 2026-08-27 修改：增加方向图数值表的进程内缓存支持。
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np


# 2026-08-27 修改：项目根目录只在模块加载时解析一次，避免高频 Pattern 查表重复解析路径。
_PROJECT_ROOT = Path(__file__).resolve().parents[2]


# 2026-08-27 修改：使用只读数值数组保存首次解析后的方向图数据。
@dataclass(frozen=True)
class _PatternTable:
    """
    保存已经完成数值化的天线方向图。

    属性：
        theta_keys: numpy.ndarray
            CSV 第一列角度对应的十分之一度整数键，保持原始行顺序。
            格式示例：np.array([0, 10, 20], dtype=np.int64)。
        phi_keys: numpy.ndarray
            CSV 首行角度对应的十分之一度整数键，保持原始列顺序。
            格式示例：np.array([0, 10, 20], dtype=np.int64)。
        gain_matrix_db: numpy.ndarray
            theta 行、phi 列对应的 float64 增益矩阵，单位 dB。
            格式示例：np.array([[0.0, -0.1], [-0.2, -0.3]], dtype=np.float64)。

    功能和实现思路：
        1. 把 CSV 中反复使用的字符串角度和增益一次性转换为数值数组；
        2. 保留原始行列顺序，以维持最近邻等距时取第一个元素的现有规则；
        3. 配合进程内缓存复用同一真实 CSV 文件的解析结果。
    """

    theta_keys: np.ndarray
    phi_keys: np.ndarray
    gain_matrix_db: np.ndarray



# ==============================
# WGS84 常量定义
# ==============================
# 说明：
# - 所有 LLH <-> ECEF 转换均基于 WGS84 椭球模型；
# - 长度单位统一为米。
WGS84_A_M = 6378137.0
WGS84_F = 1.0 / 298.257223563
WGS84_B_M = WGS84_A_M * (1.0 - WGS84_F)
WGS84_E2 = WGS84_F * (2.0 - WGS84_F)
WGS84_EP2 = (WGS84_A_M ** 2 - WGS84_B_M ** 2) / (WGS84_B_M ** 2)
WGS84_E = math.sqrt((WGS84_A_M ** 2 - WGS84_B_M ** 2) / (WGS84_A_M ** 2))

# 与参考项目保持一致的基础常量。
c = 3 * pow(10, 8)
# e = 0.0818191910428
# er = 6378 * 1000
e = WGS84_E
er = WGS84_A_M
TERMINAL_BACKSIDE_GAIN_DB = -300.0
TERMINAL_BACKSIDE_ANGLE_TOL_RAD = 1e-10
# 2026-08-21 修改：终端波束坐标系计算使用的退化判断阈值。
TERMINAL_BEAM_COORDINATE_TOL = 1e-10
# 2026-08-02 修改：卫星波束坐标系计算使用的退化判断阈值。
SATELLITE_BEAM_COORDINATE_TOL = 1e-10

SYSTEM_PATTERN_FOLDER_MAP = {
    "WB1": "System1",
    "WB2": "System2",
    "REL": "System3",
    "XW": "System4",
}

BEAM_PATTERN_FOLDER_MAP = {
    "service": "Business_Beam",
    "signaling": "Signaling_Beam",
}

SATELLITE_PATTERN_FOLDER_MAP = {
    "Polar": "LEO_Polar",
    "Tilted": "LEO_Tilted",
    "geo": "GEO_Satellite",
}


# 2026-08-27 修改：在目录和文件缓存生成键之前，先缓存其规范化绝对路径。
@lru_cache(maxsize=None)
def _normalize_pattern_path(pattern_path):
    """
    把方向图目录或文件路径转换为规范化绝对 Path。

    输入参数：
        pattern_path: str 或 Path
            方向图目录或 CSV 文件路径。
            格式示例：Path("Input_Files/Terminal/Antenna_Pattern/System4")。

    返回值：
        Path
            规范化后的绝对路径。
            格式示例：Path("D:/Project/Input_Files/Terminal/Antenna_Pattern/System4")。

    功能和实现思路：
        1. 使用 Path.resolve() 把字符串、相对路径和绝对路径统一为绝对 Path；
        2. 缓存每个原始路径参数的规范化结果，避免高频查询重复解析文件系统路径；
        3. 由后续目录缓存和数值表缓存使用规范化路径作为实际缓存键。
    """
    return Path(pattern_path).resolve()


# 2026-08-27 修改：使用规范化绝对目录作为“目录到唯一 CSV 路径”缓存键。
def _resolve_single_pattern_csv_file(pattern_dir):
    """
    解析方向图目录中唯一的 CSV 文件路径。

    输入参数：
        pattern_dir: Path
            存放方向图 CSV 文件的目录。
            格式示例：
            Path("Input_Files/System/System4/LEO_Polar/Business_Beam/Antenna_Pattern")

    返回值：
        Path
            目录中唯一的 CSV 文件路径。
            格式示例：
            Path("Input_Files/System/System4/LEO_Polar/Business_Beam/Antenna_Pattern/XXXpattern.csv")

    功能和实现思路：
        1. 先取得 pattern_dir 对应的规范化绝对路径；
        2. 使用该绝对路径调用带缓存的唯一 CSV 解析函数；
        3. 同一实际目录后续直接复用已经缓存的 CSV 文件路径。
    """
    absolute_pattern_dir = _normalize_pattern_path(pattern_dir)
    return _resolve_single_pattern_csv_file_cached(absolute_pattern_dir)


# 2026-08-27 修改：仅在绝对目录首次使用时扫描其中的唯一 CSV 文件。
@lru_cache(maxsize=None)
def _resolve_single_pattern_csv_file_cached(pattern_dir):
    """
    解析规范化绝对目录中的唯一方向图 CSV 文件。

    输入参数：
        pattern_dir: Path
            已经规范化的方向图绝对目录。
            格式示例：Path("D:/Project/Input_Files/System/System4/LEO_Polar/Business_Beam/Antenna_Pattern")。

    返回值：
        Path
            目录中唯一的方向图 CSV 绝对路径。
            格式示例：Path("D:/Project/Input_Files/System/System4/LEO_Polar/Business_Beam/Antenna_Pattern/Pattern.csv")。

    功能和实现思路：
        1. 检查 pattern_dir 是否为存在的目录；
        2. 遍历目录下一层文件，按大小写不敏感的 .csv 后缀筛选并排序；
        3. 对无 CSV 或多个 CSV 的情况继续抛出现有类型的异常；
        4. 对有效目录返回唯一 CSV 路径，并由 lru_cache 复用本次解析结果。
    """
    if not pattern_dir.is_dir():
        raise FileNotFoundError("Pattern directory not found: {}".format(pattern_dir))

    csv_files = sorted(
        item for item in pattern_dir.iterdir()
        if item.is_file() and item.suffix.lower() == ".csv"
    )
    if not csv_files:
        raise FileNotFoundError("No pattern CSV file found in directory: {}".format(pattern_dir))
    if len(csv_files) > 1:
        raise ValueError(
            "Multiple pattern CSV files found in directory: {}. Files: {}".format(
                pattern_dir,
                ", ".join(item.name for item in csv_files),
            )
        )

    return csv_files[0]


def _read_pattern_csv_rows(pattern_file):
    """
    Read an antenna pattern CSV while tolerating the encodings used by existing
    input files.
    """
    decode_errors = []
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            with pattern_file.open("r", newline="", encoding=encoding) as csv_file:
                return list(csv.reader(csv_file))
        except UnicodeDecodeError as exc:
            decode_errors.append("{}: {}".format(encoding, exc))

    raise UnicodeDecodeError(
        "utf-8-sig/gb18030",
        b"",
        0,
        1,
        "failed to decode pattern CSV {} ({})".format(
            pattern_file,
            "; ".join(decode_errors),
        ),
    )


# 2026-08-27 修改：使用规范化绝对 CSV 路径取得对应的缓存数值表。
def _load_pattern_table(pattern_file):
    """
    取得一个方向图 CSV 对应的缓存数值表。

    输入参数：
        pattern_file: str 或 Path
            方向图 CSV 文件路径。
            格式示例：Path("Input_Files/System/System4/Pattern.csv")。

    返回值：
        _PatternTable
            已经数值化并设为只读的方向图数据。
            格式示例：
            _PatternTable(
                theta_keys=np.array([0, 10], dtype=np.int64),
                phi_keys=np.array([0, 10], dtype=np.int64),
                gain_matrix_db=np.array([[0.0, -0.1], [-0.2, -0.3]], dtype=np.float64),
            )。

    功能和实现思路：
        1. 先取得 pattern_file 对应的规范化绝对路径；
        2. 使用该绝对路径调用带缓存的数值表加载函数；
        3. 同一实际 CSV 后续直接复用已经完成数值化的方向图。
    """
    absolute_pattern_file = _normalize_pattern_path(pattern_file)
    return _load_pattern_table_cached(absolute_pattern_file)


# 2026-08-27 修改：首次读取方向图时完成整表数值化，并按真实 CSV 路径缓存结果。
@lru_cache(maxsize=None)
def _load_pattern_table_cached(pattern_file):
    """
    读取并数值化一个天线方向图 CSV 文件。

    输入参数：
        pattern_file: Path
            已经规范化的方向图 CSV 绝对路径。
            格式示例：Path("D:/Project/Input_Files/System/System4/Pattern.csv")。

    返回值：
        _PatternTable
            包含 theta 十分之一度整数键、phi 十分之一度整数键和 float64 增益矩阵。
            格式示例：
            _PatternTable(
                theta_keys=np.array([0, 10], dtype=np.int64),
                phi_keys=np.array([0, 10], dtype=np.int64),
                gain_matrix_db=np.array([[0.0, -0.1], [-0.2, -0.3]], dtype=np.float64),
            )。

    功能和实现思路：
        1. 沿用现有 CSV 编码回退逻辑读取全部数据行；
        2. 使用现有 int(round(float(value) * 10)) 规则生成两个角度键数组；
        3. 校验数据区为非空矩形，并一次性转换为 float64 增益矩阵；
        4. 保留 CSV 原始角度顺序并将三个数组设为只读，供后续查表复用。
    """
    rows = _read_pattern_csv_rows(pattern_file)

    if not rows or len(rows[0]) <= 1:
        raise ValueError("Pattern CSV header is empty: {}".format(pattern_file))
    if len(rows) <= 1:
        raise ValueError("Pattern CSV data is empty: {}".format(pattern_file))

    try:
        phi_keys = np.asarray(
            [int(round(float(cell) * 10)) for cell in rows[0][1:]],
            dtype=np.int64,
        )
    except (TypeError, ValueError) as exc:
        raise ValueError(
            "Invalid phi angle in pattern CSV header: {}".format(pattern_file)
        ) from exc

    theta_keys_values = []
    gain_rows = []
    expected_columns = len(phi_keys) + 1
    for row_number, row in enumerate(rows[1:], start=2):
        if len(row) != expected_columns:
            raise ValueError(
                "Invalid pattern CSV row width at row {} in {}: expected {}, got {}".format(
                    row_number,
                    pattern_file,
                    expected_columns,
                    len(row),
                )
            )
        try:
            theta_keys_values.append(int(round(float(row[0]) * 10)))
            gain_rows.append([float(cell) for cell in row[1:]])
        except (TypeError, ValueError) as exc:
            raise ValueError(
                "Invalid numeric value at row {} in pattern CSV: {}".format(
                    row_number,
                    pattern_file,
                )
            ) from exc

    theta_keys = np.asarray(theta_keys_values, dtype=np.int64)
    gain_matrix_db = np.asarray(gain_rows, dtype=np.float64)

    theta_keys.setflags(write=False)
    phi_keys.setflags(write=False)
    gain_matrix_db.setflags(write=False)
    return _PatternTable(
        theta_keys=theta_keys,
        phi_keys=phi_keys,
        gain_matrix_db=gain_matrix_db,
    )


# 2026-08-27 修改：终端侧和卫星侧 Pattern 模式共用数值方向图最近邻查表逻辑。
def _lookup_pattern_gain_db(pattern_file, theta_key, phi_key):
    """
    从缓存的数值方向图中查找最接近角度网格点的增益。

    输入参数：
        pattern_file: Path
            方向图 CSV 文件路径。
            格式示例：Path("D:/Project/Input_Files/Terminal/Antenna_Pattern/System4/Pattern.csv")。
        theta_key: int
            theta 查询角对应的十分之一度整数键。
            格式示例：900，表示 90.0 度。
        phi_key: int
            phi 查询角对应的十分之一度整数键。
            格式示例：3590，表示 359.0 度。

    返回值：
        float
            最近方向图网格点对应的增益，单位 dB。
            格式示例：-3.25。

    功能和实现思路：
        1. 按真实 CSV 文件路径取得首次加载后缓存的数值方向图；
        2. 分别计算 theta、phi 数值轴与查询键的绝对距离；
        3. 使用 argmin 选择文件原始顺序中的第一个最近网格点；
        4. 从增益矩阵读取结果并显式转换为 Python float。
    """
    pattern_table = _load_pattern_table(pattern_file)
    theta_index = int(np.abs(pattern_table.theta_keys - theta_key).argmin())
    phi_index = int(np.abs(pattern_table.phi_keys - phi_key).argmin())
    return float(pattern_table.gain_matrix_db[theta_index, phi_index])


# 2026-08-27 修改：提供私有缓存清理入口，供测试或同进程更换方向图文件后使用。
def _clear_pattern_caches():
    """
    清除本模块已经缓存的方向图目录解析结果和数值方向图。

    输入参数：
        无。

    返回值：
        None
            本函数不返回业务数据。
            格式示例：None。

    功能和实现思路：
        1. 清除输入路径到规范化绝对路径的缓存；
        2. 清除“方向图目录到唯一 CSV 路径”缓存；
        3. 清除“真实 CSV 路径到数值方向图”缓存；
        4. 后续 Pattern 查询将重新规范化路径、扫描目录并解析方向图文件。
    """
    _normalize_pattern_path.cache_clear()
    _resolve_single_pattern_csv_file_cached.cache_clear()
    _load_pattern_table_cached.cache_clear()


# 2026-08-28 修改开始：使用 NumPy 批量计算阵列项，并保持原双循环的累计顺序。
def _calc_planar_array_factor_sum(
    array_rows,
    array_cols,
    v_row_direction,
    v_col_direction,
    w_row_direction,
    w_col_direction,
    w_phase_sign,
    spacing_wavelength_ratio,
):
    """
    计算归一化矩形平面阵列的复数阵列因子之和。

    输入参数：
        array_rows: int
            阵列行数，对应原双循环中的 m 方向。
            格式示例：30。
        array_cols: int
            阵列列数，对应原双循环中的 n 方向。
            格式示例：30。
        v_row_direction: float
            导向矢量 v 在 m 方向上的相位方向分量。
            格式示例：0.125。
        v_col_direction: float
            导向矢量 v 在 n 方向上的相位方向分量。
            格式示例：0.875。
        w_row_direction: float
            波束权值 w 在 m 方向上的相位方向分量。
            格式示例：0.120。
        w_col_direction: float
            波束权值 w 在 n 方向上的相位方向分量。
            格式示例：0.870。
        w_phase_sign: float
            波束权值 w 的复指数符号；卫星侧为 1.0，终端侧为 -1.0。
            格式示例：-1.0。
        spacing_wavelength_ratio: float
            阵元间距与波长之比，即 d / lambda。
            格式示例：0.5。

    返回值：
        numpy.complex128 或 complex
            归一化后的复数阵列因子之和。
            格式示例：np.complex128(29.75 + 0.12j)。

    功能和实现思路：
        1. 使用 range() 保留原循环对阵列行列数的输入约束，再转换成二维索引；
        2. 分别按原公式批量计算导向矢量 v 和波束权值 w，不合并两个复指数；
        3. 将 w * v 按 C 顺序展开，对应原来的“m 外层、n 内层”循环顺序；
        4. 使用 complex128 顺序累计，减少普通归约改变浮点求和顺序的影响；
        5. 空阵列返回 0j，后续仍由调用函数保持原有的功率下限或异常语义。
    """
    row_indices = np.fromiter(range(array_rows), dtype=np.float64)[:, np.newaxis]
    col_indices = np.fromiter(range(array_cols), dtype=np.float64)[np.newaxis, :]
    if row_indices.size == 0 or col_indices.size == 0:
        return 0j

    phase_scale = 2.0 * np.pi * spacing_wavelength_ratio
    v_values = np.exp(
        1j
        * phase_scale
        * (
            col_indices * v_col_direction
            + row_indices * v_row_direction
        )
    )
    normalization = 1.0 / np.sqrt(array_rows * array_cols)
    w_values = normalization * np.exp(
        w_phase_sign
        * 1j
        * phase_scale
        * (
            col_indices * w_col_direction
            + row_indices * w_row_direction
        )
    )
    weighted_terms = (w_values * v_values).ravel(order="C")
    return np.cumsum(weighted_terms, dtype=np.complex128)[-1]
# 2026-08-28 修改结束：使用 NumPy 批量计算阵列项，并保持原双循环的累计顺序。


def calc_satellite_tx_bf_gain_db(
    satellite_position_llh,
    terminal_position_llh,
    beam_center_llh,
    satellite_pattern_params,
    downlink_frequency_hz,
):
    """
    计算下行链路中卫星相控阵天线的发射波束赋形增益。

    输入参数：
        satellite_position_llh: dict
            卫星当前 LLH 位置字典。
            格式示例：
            {
                "coordinate_type": "llh",
                "longitude_deg": 120.0,
                "latitude_deg": 30.0,
                "altitude_m": 550000.0,
            }
        terminal_position_llh: dict
            终端当前 LLH 位置字典。
            格式示例：
            {
                "coordinate_type": "llh",
                "longitude_deg": 121.0,
                "latitude_deg": 31.0,
                "altitude_m": 10000.0,
            }
        beam_center_llh: dict
            当前服务波束覆盖中心 LLH 位置字典。
            格式示例：
            {
                "coordinate_type": "llh",
                "longitude_deg": 121.0,
                "latitude_deg": 31.0,
                "altitude_m": 10000.0,
            }
        satellite_pattern_params: dict
            卫星侧相控阵参数字典。
            格式示例：
            {
                "array_rows": 20,
                "array_cols": 20,
                "element_max_gain_db": 0.0,
                "vertical_3db_beamwidth_deg": 80.0,
                "horizontal_3db_beamwidth_deg": 80.0,
                "max_pattern_attenuation_db": 30.0,
                "vertical_sidelobe_attenuation_db": 30.0,
            }
        downlink_frequency_hz: float
            下行载波频率，单位 Hz。
            格式示例：19000000000.0

    返回值：
        float
            卫星发射波束赋形增益，单位 dB。
            返回值示例：25.813742

    功能和实现思路：
        1. 先计算“卫星局部坐标系下，终端方向”的 theta、phi、C 和 D；
        2. 再计算“卫星局部坐标系下，波束覆盖中心方向”的 theta、phi、C 和 D；
        3. 卫星侧增益计算仍只使用 theta 和 phi，C 和 D 仅作为角度输出保留；
        4. 按参考项目中的阵元方向图公式计算单阵元增益 AE；
        5. 按参考项目公式批量计算二维阵列项，并按原双循环顺序累计阵列因子；
        6. 返回 AE 与阵列因子对数项之和。
    """
    theta, phi, angle_c, angle_d = calc_satellite_lcs_angle(
        satellite_position_llh,
        terminal_position_llh,
    )
    theta_d = math.degrees(theta)
    phi_d = math.degrees(phi)

    theta_beam, phi_beam, angle_c_beam, angle_d_beam = calc_satellite_lcs_angle(
        satellite_position_llh,
        beam_center_llh,
    )
    theta_e = theta_beam - 0.5 * math.pi
    phi_e = phi_beam

    lambda_value = c / downlink_frequency_hz
    d = 0.5 * lambda_value

    am = satellite_pattern_params["max_pattern_attenuation_db"]
    slav = satellite_pattern_params["vertical_sidelobe_attenuation_db"]
    theta_3db = satellite_pattern_params["vertical_3db_beamwidth_deg"]
    phi_3db = satellite_pattern_params["horizontal_3db_beamwidth_deg"]
    element_max_gain_db = satellite_pattern_params["element_max_gain_db"]
    array_rows = satellite_pattern_params["array_rows"] #水平Y方向的阵列数量
    array_cols = satellite_pattern_params["array_cols"] #垂直Z方向的阵列数量

    a_ev_temp = min(12 * pow(((theta_d - 90) / theta_3db), 2), slav)
    a_ev = -a_ev_temp
    a_eh_temp = min(12 * pow((phi_d / phi_3db), 2), am)
    a_eh = -a_eh_temp
    ae_temp = min(-(a_eh + a_ev), am)
    ae = element_max_gain_db - ae_temp

    # 2026-08-28 修改开始：以二维向量化替代逐阵元 Python 双循环。
    add_wv = _calc_planar_array_factor_sum(
        array_rows=array_rows,
        array_cols=array_cols,
        v_row_direction=np.sin(theta) * np.sin(phi),
        v_col_direction=np.cos(theta),
        w_row_direction=-np.cos(theta_e) * np.sin(phi_e),
        w_col_direction=np.sin(theta_e),
        w_phase_sign=1.0,
        spacing_wavelength_ratio=d / lambda_value,
    )
    # 2026-08-28 修改结束：以二维向量化替代逐阵元 Python 双循环。

    temp = pow(np.abs(add_wv), 2)
    the_other_item = 10 * math.log(temp, 10)
    gain = ae + the_other_item
    return gain


def calc_terminal_rx_bf_gain_db(
    satellite_position_llh,
    terminal_beam_pointing_llh,
    terminal_position_llh,
    launch_azimuth_deg,
    launch_point_longitude_deg,
    launch_point_latitude_deg,
    terminal_attitude,
    antenna_attitude,
    terminal_pattern_params,
    downlink_frequency_hz,
):
    """
    计算下行链路中用户相控阵天线的接收波束赋形增益。

    输入参数：
        satellite_position_llh: dict
            卫星当前 LLH 位置字典。
            格式示例：
            {
                "coordinate_type": "llh",
                "longitude_deg": 120.0,
                "latitude_deg": 30.0,
                "altitude_m": 550000.0,
            }
        terminal_beam_pointing_llh: dict
            终端波束中心指向点的 LLH 位置字典。该位置用于计算波束权值，
            可以与当前服务卫星位置不同。
            格式示例：
            {
                "coordinate_type": "llh",
                "longitude_deg": 120.0,
                "latitude_deg": 30.0,
                "altitude_m": 550000.0,
            }
        terminal_position_llh: dict
            终端当前 LLH 位置字典。
            格式示例：
            {
                "coordinate_type": "llh",
                "longitude_deg": 121.0,
                "latitude_deg": 31.0,
                "altitude_m": 10000.0,
            }
        launch_azimuth_deg: float
            发射方位角，单位度。以发射点正北方向为 0 度，
            在当地水平面内顺时针旋转为正。
            格式示例：45.0
        launch_point_longitude_deg: float
            发射点经度，单位度。格式示例：121.0
        launch_point_latitude_deg: float
            发射点纬度，单位度。格式示例：31.0
        terminal_attitude: dict
            终端姿态字典，严格读取 pitch_deg、roll_deg、yaw_deg。
            格式示例：
            {
                "yaw_deg": 0.0,
                "pitch_deg": 0.0,
                "roll_deg": 0.0,
            }
        antenna_attitude: dict
            天线面板相对终端本体坐标系的安装姿态字典，
            严格读取 pitch_deg、yaw_deg、roll_deg。
            格式示例：
            {
                "yaw_deg": 0.0,
                "pitch_deg": 0.0,
                "roll_deg": 0.0,
            }
        terminal_pattern_params: dict
            终端侧相控阵参数字典。
            当前约定 array_rows 沿天线坐标系 +X 方向排列，
            array_cols 沿天线坐标系 +Z 方向排列。
            格式示例：
            {
                "array_rows": 30,
                "array_cols": 30,
                "element_max_gain_db": 5.0,
                "vertical_3db_beamwidth_deg": 80.0,
                "horizontal_3db_beamwidth_deg": 80.0,
                "max_pattern_attenuation_db": 30.0,
                "vertical_sidelobe_attenuation_db": 30.0,
            }
        downlink_frequency_hz: float
            下行载波频率，单位 Hz。
            格式示例：19000000000.0

    返回值：
        float
            用户接收波束赋形增益，单位 dB。
            返回值示例：34.526193

    功能和实现思路：
        1. 先计算“终端天线坐标系下，实际服务卫星观察方向”的 A、B、theta 和 phi；
        2. 若实际观察方向 A 大于 90 度，说明信号来自天线面板背向，直接返回默认小增益；
        3. 再独立计算“终端天线坐标系下，终端波束中心方向”的 A 和 B；
        4. 使用观察方向 theta 和 phi 按参考项目中的阵元方向图公式计算单阵元增益 AE；
        5. 使用观察方向 A、B 构造导向矢量，使用波束中心方向 A、B 构造波束权值；
        6. 批量计算二维阵列项，并按原双循环顺序累计阵列因子；
        7. 返回 AE 与阵列因子对数项之和。
    """
    # 2026-08-24 修改：实际服务卫星方向只用于观察方向和阵元方向图计算。
    observation_angle_a, observation_angle_b, theta, phi = calc_terminal_lcs_angle(
        satellite_position_llh,
        terminal_position_llh,
        launch_azimuth_deg,
        launch_point_longitude_deg,
        launch_point_latitude_deg,
        terminal_attitude,
        antenna_attitude,
    )
    # todo 判断增益计算方式
    # todo 读取终端对应系统的pattern文件，然后根据角A和角B查找文件，找出一个增益值并返回

    theta_d = math.degrees(theta)
    phi_d = math.degrees(phi)

    if observation_angle_a > 0.5 * math.pi + TERMINAL_BACKSIDE_ANGLE_TOL_RAD:
        return TERMINAL_BACKSIDE_GAIN_DB

    # 2026-08-24 修改：波束中心方向独立用于构造波束权值。
    beam_center_angle_a, beam_center_angle_b, _, _ = calc_terminal_lcs_angle(
        terminal_beam_pointing_llh,
        terminal_position_llh,
        launch_azimuth_deg,
        launch_point_longitude_deg,
        launch_point_latitude_deg,
        terminal_attitude,
        antenna_attitude,
    )
    lambda_value = c / downlink_frequency_hz
    d = 0.5 * lambda_value

    am = terminal_pattern_params["max_pattern_attenuation_db"]
    slav = terminal_pattern_params["vertical_sidelobe_attenuation_db"]
    theta_3db = terminal_pattern_params["vertical_3db_beamwidth_deg"]
    phi_3db = terminal_pattern_params["horizontal_3db_beamwidth_deg"]
    element_max_gain_db = terminal_pattern_params["element_max_gain_db"]
    array_rows = terminal_pattern_params["array_rows"]
    array_cols = terminal_pattern_params["array_cols"]

    a_ev_temp = min(12 * pow(((theta_d - 90) / theta_3db), 2), slav)
    a_ev = -a_ev_temp
    a_eh_temp = min(12 * pow((phi_d / phi_3db), 2), am)
    a_eh = -a_eh_temp
    ae_temp = min(-(a_eh + a_ev), am)
    ae = element_max_gain_db - ae_temp

    # 2026-08-24 修改：观察方向余弦用于导向矢量 v。
    observation_ux = math.sin(observation_angle_a) * math.sin(observation_angle_b)
    observation_uz = math.sin(observation_angle_a) * math.cos(observation_angle_b)

    # 2026-08-24 修改：波束中心方向余弦用于波束权值 w。
    # 无需对 beam_center_angle_a 减去 90 度；该转换已包含在方向余弦和负指数中。
    beam_center_ux = math.sin(beam_center_angle_a) * math.sin(beam_center_angle_b)
    beam_center_uz = math.sin(beam_center_angle_a) * math.cos(beam_center_angle_b)

    # 2026-08-28 修改开始：以二维向量化替代逐阵元 Python 双循环。
    add_wv = _calc_planar_array_factor_sum(
        array_rows=array_rows,
        array_cols=array_cols,
        v_row_direction=observation_ux,
        v_col_direction=observation_uz,
        w_row_direction=beam_center_ux,
        w_col_direction=beam_center_uz,
        w_phase_sign=-1.0,
        spacing_wavelength_ratio=d / lambda_value,
    )
    # 2026-08-28 修改结束：以二维向量化替代逐阵元 Python 双循环。

    # 2026-08-24 修改：波束失配可能形成阵列零陷，使用有限功率下限避免 log(0)。
    array_power = max(float(np.abs(add_wv) ** 2), 1e-30)
    the_other_item = 10 * math.log(array_power, 10)
    gain = ae + the_other_item
    return gain


def calc_satellite_lcs_angle(satellite_position_llh, terminal_position_llh):
    """
    计算卫星局部坐标系下终端方向的 theta、phi、C 和 D。

    输入参数：
        satellite_position_llh: dict
            卫星 LLH 位置字典。
            格式示例：
            {
                "longitude_deg": 120.0,
                "latitude_deg": 30.0,
                "altitude_m": 550000.0,
            }
        terminal_position_llh: dict
            终端 LLH 位置字典。
            格式示例：
            {
                "longitude_deg": 121.0,
                "latitude_deg": 31.0,
                "altitude_m": 10000.0,
            }

    返回值：
        tuple
            返回 `(theta_rad, phi_rad, angle_c_rad, angle_d_rad)`，
            单位为弧度。
            返回值示例：`(1.4123, 0.5321, 0.2158, -0.1158)`

    功能和实现思路：
        1. 取出终端和卫星的经纬高；
        2. 调用卫星局部坐标系角度计算函数；
        3. 保持原有 theta、phi 返回顺序不变，将新增 C、D 追加在后面。
    """
    (
        phi_value,
        theta_value,
        angle_c_value,
        angle_d_value,
    ) = calculate_azimuth_elevation_in_satellite_lcs(
        terminal_position_llh["longitude_deg"],
        terminal_position_llh["latitude_deg"],
        terminal_position_llh["altitude_m"],
        satellite_position_llh["longitude_deg"],
        satellite_position_llh["latitude_deg"],
        satellite_position_llh["altitude_m"],
    )
    return theta_value, phi_value, angle_c_value, angle_d_value


def calculate_azimuth_elevation_in_satellite_lcs(
    longitude_deg_target,
    latitude_deg_target,
    altitude_m_target,
    longitude_deg_satellite,
    latitude_deg_satellite,
    altitude_m_satellite,
):
    """
    计算卫星局部坐标系下目标方向的 theta、phi、C 和 D。

    输入参数：
        longitude_deg_target: float
            目标点经度，单位度。示例：121.0
        latitude_deg_target: float
            目标点纬度，单位度。示例：31.0
        altitude_m_target: float
            目标点高度，单位米。示例：10000.0
        longitude_deg_satellite: float
            卫星经度，单位度。示例：120.0
        latitude_deg_satellite: float
            卫星纬度，单位度。示例：30.0
        altitude_m_satellite: float
            卫星高度，单位米。示例：550000.0

    返回值：
        tuple
            返回 `(phi_rad, theta_rad, angle_c_rad, angle_d_rad)`，
            单位弧度。
            返回值示例：`(0.5321, 1.4123, 0.2158, -0.1158)`

    功能和实现思路：
        1. 先把目标点和卫星的 LLH 转成 ECEF 坐标；
        2. 再把两点转到以卫星为参考的局部坐标系；
        3. 按参考项目原始公式求出 phi 和 theta；
        4. 计算新增角 C 和 D，其中 C 从卫星 LCS 的 +X 轴量起，
           D 为方向向量在 Y-Z 平面内相对 +Y 轴的方位角，
           从 +Y 朝 +Z 转为正。
    """
    x1, y1, z1 = llh_to_ecef_coordinate(
        longitude_deg_target,
        latitude_deg_target,
        altitude_m_target,
    )
    x2, y2, z2 = llh_to_ecef_coordinate(
        longitude_deg_satellite,
        latitude_deg_satellite,
        altitude_m_satellite,
    )
    #todo 这个“[x1, y1, z1]”是坐标吗？
    #todo 是。是ECEF坐标。
    old_position_satellite = np.array([x2, y2, z2])
    old_position_target = np.array([x1, y1, z1])

    a_value = math.radians(longitude_deg_satellite) + math.pi
    b_value = math.radians(latitude_deg_satellite)
    c_value = 0

    x2, y2, z2 = gcs_to_lcs_coordinate(
        old_position_satellite,
        a_value,
        b_value,
        c_value,
    )
    x1, y1, z1 = gcs_to_lcs_coordinate(
        old_position_target,
        a_value,
        b_value,
        c_value,
    )

    xx = x1 - x2
    yy = y1 - y2
    zz = z1 - z2

    #todo [xx, yy, zz]是卫星LCS下，卫星指向终端的向量

    xxx = 0
    yyy = 0
    zzz = 1

    x_value = math.sqrt(xx ** 2 + yy ** 2 + zz ** 2)
    y_value = math.sqrt(xxx ** 2 + yyy ** 2 + zzz ** 2)
    temp_value = math.sqrt(x_value * y_value)

    aaa = (xx * xxx + yy * yyy + zz * zzz) / temp_value

    temp_value = temp_value ** 2
    a111 = math.acos((xx * xxx + yy * yyy + zz * zzz) / temp_value) # theta

    a_value = x1 - x2
    b_value = y1 - y2
    c_value = 0

    aa = 1
    bb = 0
    cc = 0

    x_value = math.sqrt(a_value ** 2 + b_value ** 2 + c_value ** 2)
    y_value = math.sqrt(aa ** 2 + bb ** 2 + cc ** 2)
    temp_value = x_value * y_value
    a11 = math.acos(
        (a_value * aa + b_value * bb + c_value * cc) / temp_value
    ) # phi



    direction_norm = math.sqrt(xx ** 2 + yy ** 2 + zz ** 2)
    angle_c_cos = max(-1.0, min(1.0, xx / direction_norm))
    angle_c = math.acos(angle_c_cos)

    angle_d_projection_norm = math.sqrt(yy ** 2 + zz ** 2)
    if angle_d_projection_norm <= 1e-10 * direction_norm:
        angle_d = 0.0
    else:
        angle_d = math.atan2(zz, yy)


    return a11, a111, angle_c, angle_d


def llh_to_ecef_coordinate(longitude_deg, latitude_deg, altitude_m):
    """
    将 LLH 位置转换为 ECEF 坐标。

    输入参数：
        longitude_deg: float
            经度，单位度。示例：120.0
        latitude_deg: float
            纬度，单位度。示例：30.0
        altitude_m: float
            高度，单位米。示例：550000.0

    返回值：
        tuple
            返回 `(x_m, y_m, z_m)`，单位米。
            返回值示例：`(-2764344.826, 4787985.688, 3449280.523)`

    功能和实现思路：
        1. 当前工程输入高度单位是米；
        2. 为保持参考项目公式主体不变，先把米转换成千米；
        3. 再按参考项目原始公式在函数内部乘回米并完成 ECEF 计算。
    """
    altitude_km = altitude_m / 1000.0
    altitude_km = altitude_km * 1000

    rn = float(
        er
        / math.sqrt(
            1
            - pow(e, 2)
            * math.sin(latitude_deg * math.pi / 180)
            * math.sin(latitude_deg * math.pi / 180)
        )
    )
    x_m = (
        (rn + altitude_km)
        * math.cos(latitude_deg * math.pi / 180)
        * math.cos(longitude_deg * math.pi / 180)
    )
    y_m = (
        (rn + altitude_km)
        * math.cos(latitude_deg * math.pi / 180)
        * math.sin(longitude_deg * math.pi / 180)
    )
    z_m = (
        (rn * (1 - pow(e, 2)) + altitude_km)
        * math.sin(latitude_deg * math.pi / 180)
    )
    return x_m, y_m, z_m


def gcs_to_lcs_coordinate(old_position, alpha_rad, beta_rad, gamma_rad):
    """
    将 GCS 坐标转换到局部坐标系。

    输入参数：
        old_position: numpy.ndarray
            原始三维坐标向量。
            格式示例：np.array([1000.0, 2000.0, 3000.0])
        alpha_rad: float
            旋转角 alpha，单位弧度。示例：1.2
        beta_rad: float
            旋转角 beta，单位弧度。示例：0.5
        gamma_rad: float
            旋转角 gamma，单位弧度。示例：0.0

    返回值：
        numpy.ndarray
            新局部坐标系下的三维坐标向量。
            返回值示例：np.array([12.3, -45.6, 78.9])

    功能和实现思路：
        1. 构造与参考项目一致的三维旋转矩阵；
        2. 对原坐标执行逆旋转；
        3. 返回局部坐标系下的新坐标。
    """
    rotation_matrix = np.array(
        [
            [
                np.cos(alpha_rad) * np.cos(beta_rad),
                np.cos(alpha_rad) * np.sin(beta_rad) * np.sin(gamma_rad)
                - np.sin(alpha_rad) * np.cos(gamma_rad),
                np.cos(alpha_rad) * np.sin(beta_rad) * np.cos(gamma_rad)
                + np.sin(alpha_rad) * np.sin(gamma_rad),
            ],
            [
                np.sin(alpha_rad) * np.cos(beta_rad),
                np.sin(alpha_rad) * np.sin(beta_rad) * np.sin(gamma_rad)
                + np.cos(alpha_rad) * np.cos(gamma_rad),
                np.sin(alpha_rad) * np.sin(beta_rad) * np.cos(gamma_rad)
                - np.cos(alpha_rad) * np.sin(gamma_rad),
            ],
            [
                -np.sin(beta_rad),
                np.cos(beta_rad) * np.sin(gamma_rad),
                np.cos(beta_rad) * np.cos(gamma_rad),
            ],
        ]
    )

    new_position = np.dot(np.linalg.inv(rotation_matrix), old_position)
    return new_position


# 2026-08-02 修改开始：新增卫星波束坐标系相关的公开坐标计算函数。
def calc_satellite_lcs_relative_vector(
    satellite_position_llh,
    target_position_llh,
):
    """
    计算卫星 LCS 中从卫星指向目标位置的相对向量。

    输入参数：
        satellite_position_llh: dict
            卫星当前 LLH 位置字典。
            格式示例：
            {
                "coordinate_type": "llh",
                "longitude_deg": 120.0,
                "latitude_deg": 30.0,
                "altitude_m": 550000.0,
            }
        target_position_llh: dict
            目标位置的 LLH 字典，目标可以是终端或波束覆盖中心。
            格式示例：
            {
                "coordinate_type": "llh",
                "longitude_deg": 121.0,
                "latitude_deg": 31.0,
                "altitude_m": 10000.0,
            }

    返回值：
        numpy.ndarray
            卫星 LCS 中从卫星指向目标的三维相对向量，单位米，形状为 `(3,)`。
            返回值示例：`np.array([520000.0, -85000.0, 120000.0])`。

    功能和实现思路：
        1. 分别将卫星和目标的 LLH 位置转换为 ECEF 绝对坐标；
        2. 使用卫星经纬度构造同一组 ECEF 到卫星 LCS 的旋转参数；
        3. 分别将卫星和目标的 ECEF 绝对坐标旋转到卫星 LCS；
        4. 在卫星 LCS 中使用目标位置减去卫星位置，得到卫星指向目标的相对向量。
    """
    satellite_ecef = np.array(
        llh_to_ecef_coordinate(
            satellite_position_llh["longitude_deg"],
            satellite_position_llh["latitude_deg"],
            satellite_position_llh["altitude_m"],
        ),
        dtype=float,
    )
    target_ecef = np.array(
        llh_to_ecef_coordinate(
            target_position_llh["longitude_deg"],
            target_position_llh["latitude_deg"],
            target_position_llh["altitude_m"],
        ),
        dtype=float,
    )

    alpha_rad = math.radians(satellite_position_llh["longitude_deg"]) + math.pi
    beta_rad = math.radians(satellite_position_llh["latitude_deg"])
    gamma_rad = 0.0

    satellite_lcs = gcs_to_lcs_coordinate(
        satellite_ecef,
        alpha_rad,
        beta_rad,
        gamma_rad,
    )
    target_lcs = gcs_to_lcs_coordinate(
        target_ecef,
        alpha_rad,
        beta_rad,
        gamma_rad,
    )
    relative_vector_lcs = np.asarray(target_lcs - satellite_lcs, dtype=float)

    if relative_vector_lcs.shape != (3,) or not np.all(np.isfinite(relative_vector_lcs)):
        raise ValueError("Satellite LCS relative vector must contain three finite values.")
    return relative_vector_lcs


def build_satellite_beam_coordinate_system(beam_direction_lcs):
    """
    在卫星 LCS 中根据波束指向构建右手波束坐标系。

    输入参数：
        beam_direction_lcs: numpy.ndarray
            卫星 LCS 中从卫星指向波束覆盖中心的三维向量，形状为 `(3,)`。
            格式示例：`np.array([520000.0, -85000.0, 120000.0])`。

    返回值：
        numpy.ndarray
            形状为 `(3, 3)` 的波束坐标系矩阵，三列依次为
            `X_B`、`Y_B`、`Z_B` 在卫星 LCS 中的坐标。
            返回值示例：`np.eye(3)`。

    功能和实现思路：
        1. 将波束指向向量归一化，作为波束坐标系的 `X_B` 轴；
        2. 将卫星 LCS 的 `+Y_L` 轴投影到波束主轴的法平面并归一化，得到 `Y_B` 轴；
        3. 按右手定则计算 `Z_B = X_B × Y_B`；
        4. 以三个波束坐标轴为列组成坐标系矩阵并返回。
    """
    beam_direction_lcs = np.asarray(beam_direction_lcs, dtype=float)
    if beam_direction_lcs.shape != (3,) or not np.all(np.isfinite(beam_direction_lcs)):
        raise ValueError("beam_direction_lcs must contain three finite values.")

    beam_direction_norm = float(np.linalg.norm(beam_direction_lcs))
    if beam_direction_norm <= SATELLITE_BEAM_COORDINATE_TOL:
        raise ValueError("Beam coverage center cannot coincide with the satellite position.")

    beam_x_axis_lcs = beam_direction_lcs / beam_direction_norm
    satellite_y_axis_lcs = np.array([0.0, 1.0, 0.0])
    beam_y_projection_lcs = (
        satellite_y_axis_lcs
        - np.dot(satellite_y_axis_lcs, beam_x_axis_lcs) * beam_x_axis_lcs
    )
    beam_y_projection_norm = float(np.linalg.norm(beam_y_projection_lcs))
    if beam_y_projection_norm <= SATELLITE_BEAM_COORDINATE_TOL:
        raise ValueError(
            "Beam direction cannot be parallel or nearly parallel to the "
            "satellite LCS +Y_L or -Y_L axis."
        )

    beam_y_axis_lcs = beam_y_projection_lcs / beam_y_projection_norm
    beam_z_axis_lcs = np.cross(beam_x_axis_lcs, beam_y_axis_lcs)
    return np.column_stack(
        (beam_x_axis_lcs, beam_y_axis_lcs, beam_z_axis_lcs)
    )


def satellite_lcs_to_beam_coordinate(vector_lcs, beam_coordinate_system):
    """
    将卫星 LCS 中的相对向量转换到波束坐标系。

    输入参数：
        vector_lcs: numpy.ndarray
            卫星 LCS 中的三维相对向量，形状为 `(3,)`。
            格式示例：`np.array([520000.0, -85000.0, 120000.0])`。
        beam_coordinate_system: numpy.ndarray
            波束坐标系矩阵，形状为 `(3, 3)`，三列依次为
            `X_B`、`Y_B`、`Z_B` 在卫星 LCS 中的坐标。
            格式示例：`np.eye(3)`。

    返回值：
        numpy.ndarray
            输入相对向量在波束坐标系中的三维坐标，形状为 `(3,)`。
            返回值示例：`np.array([530000.0, 12000.0, -8000.0])`。

    功能和实现思路：
        1. 检查相对向量和波束坐标系矩阵的形状及有限性；
        2. 波束坐标轴按列存储，因此使用坐标系矩阵的转置乘以卫星 LCS 向量；
        3. 返回相对向量在波束坐标系中的三个坐标分量。
    """
    vector_lcs = np.asarray(vector_lcs, dtype=float)
    beam_coordinate_system = np.asarray(beam_coordinate_system, dtype=float)
    if vector_lcs.shape != (3,) or not np.all(np.isfinite(vector_lcs)):
        raise ValueError("vector_lcs must contain three finite values.")
    if (
        beam_coordinate_system.shape != (3, 3)
        or not np.all(np.isfinite(beam_coordinate_system))
    ):
        raise ValueError(
            "beam_coordinate_system must be a 3-by-3 matrix of finite values."
        )

    return np.dot(beam_coordinate_system.T, vector_lcs)


def calc_satellite_beam_cd_angle(direction_beam):
    """
    计算波束坐标系中目标方向的 C 角和 D 角。

    输入参数：
        direction_beam: numpy.ndarray
            波束坐标系中从卫星指向目标的三维向量，形状为 `(3,)`。
            格式示例：`np.array([530000.0, 12000.0, -8000.0])`。

    返回值：
        tuple
            `(angle_c_rad, angle_d_rad)`，单位弧度。
            返回值示例：`(0.0272, -0.5880)`。

    功能和实现思路：
        1. C 角从波束坐标系 `+X_B` 轴量起，范围为 0~pi；
        2. D 角使用 `atan2(z_B, y_B)` 计算，范围为 (-pi, pi]；
        3. 目标位于波束坐标系 X 轴上时，D 角固定取 0。
    """
    direction_beam = np.asarray(direction_beam, dtype=float)
    if direction_beam.shape != (3,) or not np.all(np.isfinite(direction_beam)):
        raise ValueError("direction_beam must contain three finite values.")

    direction_norm = float(np.linalg.norm(direction_beam))
    if direction_norm <= SATELLITE_BEAM_COORDINATE_TOL:
        raise ValueError("Terminal position cannot coincide with the satellite position.")

    x_beam, y_beam, z_beam = direction_beam
    yz_projection_norm = math.hypot(y_beam, z_beam)
    angle_c_rad = math.atan2(yz_projection_norm, x_beam)
    if yz_projection_norm <= SATELLITE_BEAM_COORDINATE_TOL * direction_norm:
        angle_d_rad = 0.0
    else:
        angle_d_rad = math.atan2(z_beam, y_beam)

    return angle_c_rad, angle_d_rad
# 2026-08-02 修改结束：新增卫星波束坐标系相关的公开坐标计算函数。


def calc_terminal_lcs_angle(
    satellite_position_llh,
    terminal_position_llh,
    launch_azimuth_deg,
    launch_point_longitude_deg,
    launch_point_latitude_deg,
    terminal_attitude,
    antenna_attitude,
):
    """
    计算终端天线坐标系下卫星方向的 A、B、theta 和 phi。

    输入参数：
        satellite_position_llh: dict
            卫星 LLH 位置字典。
            格式示例：
            {
                "longitude_deg": 120.0,
                "latitude_deg": 30.0,
                "altitude_m": 550000.0,
            }
        terminal_position_llh: dict
            终端 LLH 位置字典。
            格式示例：
            {
                "longitude_deg": 121.0,
                "latitude_deg": 31.0,
                "altitude_m": 10000.0,
            }
        launch_azimuth_deg: float
            发射方位角，单位度。以发射点正北方向为 0 度，
            在当地水平面内顺时针旋转为正。
        launch_point_longitude_deg: float
            发射点经度，单位度。
            格式示例：121.0
        launch_point_latitude_deg: float
            发射点纬度，单位度。
            格式示例：31.0
        terminal_attitude: dict
            终端姿态字典。
            格式示例：
            {
                "yaw_deg": 0.0,
                "pitch_deg": 0.0,
                "roll_deg": 0.0,
            }
        antenna_attitude: dict
            天线面板相对终端本体坐标系的安装姿态字典。
            格式示例：
            {
                "yaw_deg": 0.0,
                "pitch_deg": 0.0,
                "roll_deg": 0.0,
            }

    返回值：
        tuple
            返回 `(angle_a_rad, angle_b_rad, theta_rad, phi_rad)`，
            单位为弧度。
            返回值示例：`(0.2874, 0.2158, 1.2874, 0.1158)`

    功能和实现思路：
        1. 取出卫星和终端的经纬高；
        2. 取出独立传入的发射点经纬度和发射方位角；
        3. 取出终端姿态字典中的 pitch、yaw、roll；
        4. 取出天线安装姿态字典中的 pitch、yaw、roll；
        5. 调用终端局部坐标系角度计算函数；
        6. 返回天线坐标系自定义角 A、B 和 3GPP 角 theta、phi。
    """
    angle_a_value, angle_b_value, theta_value, phi_value = (
        calculate_azimuth_elevation_in_terminal_lcs(
            satellite_position_llh["longitude_deg"],
            satellite_position_llh["latitude_deg"],
            satellite_position_llh["altitude_m"],
            terminal_position_llh["longitude_deg"],
            terminal_position_llh["latitude_deg"],
            terminal_position_llh["altitude_m"],
            launch_point_longitude_deg,
            launch_point_latitude_deg,
            launch_azimuth_deg,
            terminal_attitude["pitch_deg"],
            terminal_attitude["yaw_deg"],
            terminal_attitude["roll_deg"],
            antenna_attitude["pitch_deg"],
            antenna_attitude["yaw_deg"],
            antenna_attitude["roll_deg"],
        )
    )
    return angle_a_value, angle_b_value, theta_value, phi_value

def ecef_to_launch_coordinate(
    old_position,
    longitude_deg,
    latitude_deg,
    launch_azimuth_deg,
):
    """
    将 ECEF 坐标转换到终端发射坐标系。

    发射坐标系定义：
        1. 原点位于发射点；
        2. Y 轴与过发射点的参考椭球体外法线方向一致，垂直向上；
        3. X 轴垂直于 Y 轴，在当地水平面内指向发射方位角方向；
        4. Z 轴由 X 轴和 Y 轴按右手系确定。

    输入参数：
        old_position: numpy.ndarray
            ECEF 坐标系下的三维绝对坐标向量，单位米。
            格式示例：np.array([1000.0, 2000.0, 3000.0])
        longitude_deg: float
            发射点经度，单位度。
            格式示例：121.0
        latitude_deg: float
            发射点纬度，单位度。
            格式示例：31.0
        launch_azimuth_deg: float
            发射方位角，单位度。以发射点正北方向为 0 度，
            在当地水平面内顺时针旋转为正。
            格式示例：45.0

    返回值：
        numpy.ndarray
            发射坐标系下的三维绝对坐标向量，单位米。
            返回值示例：np.array([12.3, -45.6, 78.9])

    功能和实现思路：
        1. 原点位于发射点；
        2. Y 轴与过发射点的参考椭球体外法线方向一致，垂直向上；
        3. X 轴垂直于 Y 轴，在当地水平面内指向发射方位角方向；
        4. Z 轴由 X 轴和 Y 轴按右手系确定。
        本函数只做坐标轴旋转，不做平移。调用方会先分别转换
        终端和卫星的绝对坐标，再通过二者相减得到相对方向向量。
    """
    longitude_rad = math.radians(longitude_deg)
    latitude_rad = math.radians(latitude_deg)
    launch_azimuth_rad = math.radians(launch_azimuth_deg)

    east_axis = np.array(
        [
            -np.sin(longitude_rad),
            np.cos(longitude_rad),
            0.0,
        ]
    )
    north_axis = np.array(
        [
            -np.sin(latitude_rad) * np.cos(longitude_rad),
            -np.sin(latitude_rad) * np.sin(longitude_rad),
            np.cos(latitude_rad),
        ]
    )
    up_axis = np.array(
        [
            np.cos(latitude_rad) * np.cos(longitude_rad),
            np.cos(latitude_rad) * np.sin(longitude_rad),
            np.sin(latitude_rad),
        ]
    )

    launch_x_axis = (
        np.cos(launch_azimuth_rad) * north_axis
        + np.sin(launch_azimuth_rad) * east_axis
    )
    launch_y_axis = up_axis
    launch_z_axis = np.cross(launch_x_axis, launch_y_axis)

    rotation_matrix = np.array(
        [
            launch_x_axis,
            launch_y_axis,
            launch_z_axis,
        ]
    )

    new_position = np.dot(rotation_matrix, old_position)
    return new_position


def launch_to_body_coordinate(
    old_position,
    pitch_deg,
    yaw_deg,
    roll_deg,
):
    """
    将终端发射坐标系坐标转换到终端本体坐标系。

    本体系零姿态时与发射坐标系重合。姿态角按以下顺序和正方向定义：
        1. pitch 绕 +Z 轴右手为正；
        2. yaw 绕 +Y 轴右手为正；
        3. roll 绕 +X 轴右手为正。

    输入参数：
        old_position: numpy.ndarray
            发射坐标系下的三维绝对坐标向量，单位米。
            格式示例：np.array([1000.0, 2000.0, 3000.0])
        pitch_deg: float
            俯仰角，单位度。绕 +Z 轴右手为正。
            格式示例：2.0
        yaw_deg: float
            偏航角，单位度。绕 +Y 轴右手为正。
            格式示例：10.0
        roll_deg: float
            滚动角，单位度。绕 +X 轴右手为正。
            格式示例：-3.0

    返回值：
        numpy.ndarray
            本体坐标系下的三维绝对坐标向量，单位米。
            返回值示例：np.array([12.3, -45.6, 78.9])

    功能和实现思路：
        本体系零姿态时与发射坐标系重合。姿态角按以下顺序和正方向定义：
        1. pitch 绕 +Z 轴右手为正；
        2. yaw 绕 +Y 轴右手为正；
        3. roll 绕 +X 轴右手为正。
        本函数直接构造“发射坐标 -> 本体坐标”的旋转矩阵，
        因此使用 rotation_matrix 直接左乘输入坐标。
    """
    pitch_rad = math.radians(pitch_deg)
    yaw_rad = math.radians(yaw_deg)
    roll_rad = math.radians(roll_deg)

    cos_pitch = np.cos(pitch_rad)
    sin_pitch = np.sin(pitch_rad)
    cos_yaw = np.cos(yaw_rad)
    sin_yaw = np.sin(yaw_rad)
    cos_roll = np.cos(roll_rad)
    sin_roll = np.sin(roll_rad)

    rotation_matrix = np.array(
        [
            [
                cos_pitch * cos_yaw,
                sin_pitch * cos_yaw,
                -sin_yaw,
            ],
            [
                cos_pitch * sin_yaw * sin_roll
                - sin_pitch * cos_roll,
                sin_pitch * sin_yaw * sin_roll
                + cos_pitch * cos_roll,
                cos_yaw * sin_roll,
            ],
            [
                cos_pitch * sin_yaw * cos_roll
                + sin_pitch * sin_roll,
                sin_pitch * sin_yaw * cos_roll
                - cos_pitch * sin_roll,
                cos_yaw * cos_roll,
            ],
        ]
    )

    new_position = np.dot(rotation_matrix, old_position)
    return new_position


def body_to_antenna_coordinate(
    old_position,
    pitch_deg,
    yaw_deg,
    roll_deg,
):
    """
    将终端本体坐标系坐标转换到终端天线坐标系。

    输入参数：
        old_position: numpy.ndarray
            终端本体坐标系下的三维绝对坐标向量，单位米。
            格式示例：np.array([1000.0, 2000.0, 3000.0])
        pitch_deg: float
            天线相对本体系的俯仰角，单位度。绕 +Z 轴右手为正。
            格式示例：2.0
        yaw_deg: float
            天线相对本体系的偏航角，单位度。绕 +Y 轴右手为正。
            格式示例：10.0
        roll_deg: float
            天线相对本体系的滚动角，单位度。绕 +X 轴右手为正。
            格式示例：-3.0

    返回值：
        numpy.ndarray
            终端天线坐标系下的三维绝对坐标向量，单位米。
            返回值示例：np.array([12.3, -45.6, 78.9])

    功能和实现思路：
        天线安装零姿态时，天线坐标系与终端本体坐标系重合；
        天线面板位于天线坐标系 X-Z 平面，主瓣基准方向为 +Y。
        姿态角按以下顺序和正方向定义：
        1. pitch 绕 +Z 轴右手为正；
        2. yaw 绕 +Y 轴右手为正；
        3. roll 绕 +X 轴右手为正。
        本函数直接构造“本体坐标 -> 天线坐标”的旋转矩阵，
        因此使用 rotation_matrix 直接左乘输入坐标。
    """
    pitch_rad = math.radians(pitch_deg)
    yaw_rad = math.radians(yaw_deg)
    roll_rad = math.radians(roll_deg)

    cos_pitch = np.cos(pitch_rad)
    sin_pitch = np.sin(pitch_rad)
    cos_yaw = np.cos(yaw_rad)
    sin_yaw = np.sin(yaw_rad)
    cos_roll = np.cos(roll_rad)
    sin_roll = np.sin(roll_rad)

    rotation_matrix = np.array(
        [
            [
                cos_pitch * cos_yaw,
                sin_pitch * cos_yaw,
                -sin_yaw,
            ],
            [
                cos_pitch * sin_yaw * sin_roll
                - sin_pitch * cos_roll,
                sin_pitch * sin_yaw * sin_roll
                + cos_pitch * cos_roll,
                cos_yaw * sin_roll,
            ],
            [
                cos_pitch * sin_yaw * cos_roll
                + sin_pitch * sin_roll,
                sin_pitch * sin_yaw * cos_roll
                - cos_pitch * sin_roll,
                cos_yaw * cos_roll,
            ],
        ]
    )

    new_position = np.dot(rotation_matrix, old_position)
    return new_position


# 2026-08-21 修改开始：新增终端波束坐标系相关的公开坐标计算函数。
def calc_terminal_antenna_relative_vector(
    target_position_llh,
    terminal_position_llh,
    launch_azimuth_deg,
    launch_point_longitude_deg,
    launch_point_latitude_deg,
    terminal_attitude,
    antenna_attitude,
):
    """
    计算终端天线坐标系中从终端指向目标位置的相对向量。

    输入参数：
        target_position_llh: dict
            目标位置的 LLH 字典，目标可以是服务卫星或终端波束指向点。
            格式示例：
            {
                "coordinate_type": "llh",
                "longitude_deg": 120.0,
                "latitude_deg": 30.0,
                "altitude_m": 550000.0,
            }
        terminal_position_llh: dict
            终端当前 LLH 位置字典。
            格式示例：
            {
                "coordinate_type": "llh",
                "longitude_deg": 121.0,
                "latitude_deg": 31.0,
                "altitude_m": 10000.0,
            }
        launch_azimuth_deg: float
            终端发射方位角，单位度。格式示例：45.0。
        launch_point_longitude_deg: float
            发射点经度，单位度。格式示例：121.0。
        launch_point_latitude_deg: float
            发射点纬度，单位度。格式示例：31.0。
        terminal_attitude: dict
            终端姿态字典。
            格式示例：
            {
                "yaw_deg": 0.0,
                "pitch_deg": 2.0,
                "roll_deg": -3.0,
            }
        antenna_attitude: dict
            天线相对终端本体坐标系的安装姿态字典。
            格式示例：
            {
                "yaw_deg": 0.0,
                "pitch_deg": 0.0,
                "roll_deg": 120.0,
            }

    返回值：
        numpy.ndarray
            终端天线坐标系中从终端指向目标的三维相对向量，
            单位米，形状为 `(3,)`。
            返回值示例：`np.array([12000.0, 530000.0, -8000.0])`。

    功能和实现思路：
        1. 分别将目标和终端的 LLH 位置转换为 ECEF 绝对坐标；
        2. 分别将两个绝对坐标依次转换到发射坐标系、终端本体坐标系和天线坐标系；
        3. 在终端天线坐标系中使用目标位置减去终端位置；
        4. 返回终端指向目标的相对向量。
    """
    target_ecef = np.array(
        llh_to_ecef_coordinate(
            target_position_llh["longitude_deg"],
            target_position_llh["latitude_deg"],
            target_position_llh["altitude_m"],
        ),
        dtype=float,
    )
    terminal_ecef = np.array(
        llh_to_ecef_coordinate(
            terminal_position_llh["longitude_deg"],
            terminal_position_llh["latitude_deg"],
            terminal_position_llh["altitude_m"],
        ),
        dtype=float,
    )

    terminal_launch = ecef_to_launch_coordinate(
        terminal_ecef,
        launch_point_longitude_deg,
        launch_point_latitude_deg,
        launch_azimuth_deg,
    )
    target_launch = ecef_to_launch_coordinate(
        target_ecef,
        launch_point_longitude_deg,
        launch_point_latitude_deg,
        launch_azimuth_deg,
    )

    terminal_body = launch_to_body_coordinate(
        terminal_launch,
        terminal_attitude["pitch_deg"],
        terminal_attitude["yaw_deg"],
        terminal_attitude["roll_deg"],
    )
    target_body = launch_to_body_coordinate(
        target_launch,
        terminal_attitude["pitch_deg"],
        terminal_attitude["yaw_deg"],
        terminal_attitude["roll_deg"],
    )

    terminal_antenna = body_to_antenna_coordinate(
        terminal_body,
        antenna_attitude["pitch_deg"],
        antenna_attitude["yaw_deg"],
        antenna_attitude["roll_deg"],
    )
    target_antenna = body_to_antenna_coordinate(
        target_body,
        antenna_attitude["pitch_deg"],
        antenna_attitude["yaw_deg"],
        antenna_attitude["roll_deg"],
    )

    relative_vector_antenna = np.asarray(
        target_antenna - terminal_antenna,
        dtype=float,
    )
    if (
        relative_vector_antenna.shape != (3,)
        or not np.all(np.isfinite(relative_vector_antenna))
    ):
        raise ValueError(
            "Terminal antenna relative vector must contain three finite values."
        )
    return relative_vector_antenna


def build_terminal_beam_coordinate_system(beam_direction_antenna):
    """
    在终端天线坐标系中根据波束指向构建右手波束坐标系。

    输入参数：
        beam_direction_antenna: numpy.ndarray
            终端天线坐标系中从终端指向波束指向点的三维向量，形状为 `(3,)`。
            格式示例：`np.array([12000.0, 530000.0, -8000.0])`。

    返回值：
        numpy.ndarray
            形状为 `(3, 3)` 的波束坐标系矩阵，三列依次为
            `X_B`、`Y_B`、`Z_B` 在终端天线坐标系中的坐标。
            返回值示例：`np.eye(3)`。

    功能和实现思路：
        1. 将波束指向向量归一化，作为波束坐标系的 `Y_B` 主轴；
        2. 将终端天线坐标系的 `+Z_A` 轴投影到波束主轴的法平面并归一化，得到 `Z_B` 轴；
        3. 若波束主轴接近 `+Z_A` 或 `-Z_A`，则直接抛出异常，不使用备用参考轴；
        4. 按右手定则计算 `X_B = Y_B × Z_B`；
        5. 以三个波束坐标轴为列组成坐标系矩阵并返回。
    """
    beam_direction_antenna = np.asarray(beam_direction_antenna, dtype=float)
    if (
        beam_direction_antenna.shape != (3,)
        or not np.all(np.isfinite(beam_direction_antenna))
    ):
        raise ValueError("beam_direction_antenna must contain three finite values.")

    beam_direction_norm = float(np.linalg.norm(beam_direction_antenna))
    if beam_direction_norm <= TERMINAL_BEAM_COORDINATE_TOL:
        raise ValueError(
            "Terminal beam pointing position cannot coincide with terminal position."
        )

    beam_y_axis_antenna = beam_direction_antenna / beam_direction_norm
    antenna_z_axis = np.array([0.0, 0.0, 1.0])
    beam_z_projection_antenna = (
        antenna_z_axis
        - np.dot(antenna_z_axis, beam_y_axis_antenna) * beam_y_axis_antenna
    )
    beam_z_projection_norm = float(np.linalg.norm(beam_z_projection_antenna))
    if beam_z_projection_norm <= TERMINAL_BEAM_COORDINATE_TOL:
        raise ValueError(
            "Terminal beam direction cannot be parallel or nearly parallel to "
            "the terminal antenna +Z_A or -Z_A axis."
        )

    beam_z_axis_antenna = beam_z_projection_antenna / beam_z_projection_norm
    beam_x_axis_antenna = np.cross(
        beam_y_axis_antenna,
        beam_z_axis_antenna,
    )
    return np.column_stack(
        (beam_x_axis_antenna, beam_y_axis_antenna, beam_z_axis_antenna)
    )


def terminal_antenna_to_beam_coordinate(
    vector_antenna,
    beam_coordinate_system,
):
    """
    将终端天线坐标系中的相对向量转换到终端波束坐标系。

    输入参数：
        vector_antenna: numpy.ndarray
            终端天线坐标系中的三维相对向量，形状为 `(3,)`。
            格式示例：`np.array([12000.0, 530000.0, -8000.0])`。
        beam_coordinate_system: numpy.ndarray
            终端波束坐标系矩阵，形状为 `(3, 3)`，三列依次为
            `X_B`、`Y_B`、`Z_B` 在终端天线坐标系中的坐标。
            格式示例：`np.eye(3)`。

    返回值：
        numpy.ndarray
            输入相对向量在终端波束坐标系中的三维坐标，形状为 `(3,)`。
            返回值示例：`np.array([0.0, 530200.0, 0.0])`。

    功能和实现思路：
        1. 检查相对向量和波束坐标系矩阵的形状及有限性；
        2. 波束坐标轴按列存储，因此使用坐标系矩阵的转置乘以天线坐标系向量；
        3. 返回相对向量在终端波束坐标系中的三个坐标分量。
    """
    vector_antenna = np.asarray(vector_antenna, dtype=float)
    beam_coordinate_system = np.asarray(beam_coordinate_system, dtype=float)
    if vector_antenna.shape != (3,) or not np.all(np.isfinite(vector_antenna)):
        raise ValueError("vector_antenna must contain three finite values.")
    if (
        beam_coordinate_system.shape != (3, 3)
        or not np.all(np.isfinite(beam_coordinate_system))
    ):
        raise ValueError(
            "beam_coordinate_system must be a 3-by-3 matrix of finite values."
        )

    return np.dot(beam_coordinate_system.T, vector_antenna)


def calc_terminal_beam_ab_angle(direction_beam):
    """
    计算终端波束坐标系中目标方向的 A 角和 B 角。

    输入参数：
        direction_beam: numpy.ndarray
            终端波束坐标系中从终端指向目标的三维向量，形状为 `(3,)`。
            格式示例：`np.array([12000.0, 530000.0, -8000.0])`。

    返回值：
        tuple
            `(angle_a_rad, angle_b_rad)`，单位弧度。
            返回值示例：`(0.0272, 2.1588)`。

    功能和实现思路：
        1. A 角使用原有 `acos(y_B / norm)` 形式，从波束坐标系 `+Y_B` 主轴量起；
        2. B 角使用 `atan2(x_B, z_B)` 计算，范围为 `(-pi, pi]`；
        3. 目标位于波束坐标系 Y 轴上时，B 角固定取 0。
    """
    direction_beam = np.asarray(direction_beam, dtype=float)
    if direction_beam.shape != (3,) or not np.all(np.isfinite(direction_beam)):
        raise ValueError("direction_beam must contain three finite values.")

    direction_norm = float(np.linalg.norm(direction_beam))
    if direction_norm <= TERMINAL_BEAM_COORDINATE_TOL:
        raise ValueError("Terminal target direction vector cannot be zero.")

    x_beam, y_beam, z_beam = direction_beam
    angle_a_cos = max(-1.0, min(1.0, y_beam / direction_norm))
    angle_a_rad = math.acos(angle_a_cos)

    xz_projection_norm = math.hypot(x_beam, z_beam)
    if xz_projection_norm <= TERMINAL_BEAM_COORDINATE_TOL * direction_norm:
        angle_b_rad = 0.0
    else:
        angle_b_rad = math.atan2(x_beam, z_beam)

    return angle_a_rad, angle_b_rad
# 2026-08-21 修改结束：新增终端波束坐标系相关的公开坐标计算函数。


def calculate_azimuth_elevation_in_terminal_lcs(
    longitude_deg_satellite,
    latitude_deg_satellite,
    altitude_m_satellite,
    longitude_deg_terminal,
    latitude_deg_terminal,
    altitude_m_terminal,
    launch_point_longitude_deg,
    launch_point_latitude_deg,
    launch_azimuth_deg,
    pitch_deg,
    yaw_deg,
    roll_deg,
    antenna_pitch_deg,
    antenna_yaw_deg,
    antenna_roll_deg,
):
    """
    计算终端天线坐标系下卫星方向的 A、B、theta 和 phi。

    输入参数：
        longitude_deg_satellite: float
            卫星经度，单位度。示例：120.0
        latitude_deg_satellite: float
            卫星纬度，单位度。示例：30.0
        altitude_m_satellite: float
            卫星高度，单位米。示例：550000.0
        longitude_deg_terminal: float
            终端经度，单位度。示例：121.0
        latitude_deg_terminal: float
            终端纬度，单位度。示例：31.0
        altitude_m_terminal: float
            终端高度，单位米。示例：10000.0
        launch_point_longitude_deg: float
            发射点经度，单位度。示例：121.0
        launch_point_latitude_deg: float
            发射点纬度，单位度。示例：31.0
        launch_azimuth_deg: float
            发射方位角，单位度。以正北方向为 0 度，
            在当地水平面内顺时针旋转为正。
        pitch_deg: float
            俯仰角，单位度。示例：2.0
        yaw_deg: float
            偏航角，单位度。示例：10.0
        roll_deg: float
            横滚角，单位度。示例：-3.0
        antenna_pitch_deg: float
            天线相对本体系的俯仰角，单位度。示例：0.0
        antenna_yaw_deg: float
            天线相对本体系的偏航角，单位度。示例：0.0
        antenna_roll_deg: float
            天线相对本体系的滚动角，单位度。示例：0.0

    返回值：
        tuple
            返回 `(angle_a_rad, angle_b_rad, theta_rad, phi_rad)`，
            单位弧度。
            返回值示例：`(0.2874, 0.2158, 1.2874, 0.1158)`

    功能和实现思路：
        1. 先把卫星和终端的 LLH 转成 ECEF 坐标；
        2. 使用固定发射点经纬度和发射方位角，再分别转到终端发射坐标系；
        3. 再分别转到终端本体坐标系；
        4. 再分别转到终端天线坐标系；
        5. 二者相减得到天线坐标系下终端指向卫星的方向向量；
        6. 计算自定义角 A 和 B；
        7. 按天线 3GPP 局部坐标系映射关系计算 theta 和 phi。
    """
    x1, y1, z1 = llh_to_ecef_coordinate(
        longitude_deg_satellite,
        latitude_deg_satellite,
        altitude_m_satellite,
    )
    x2, y2, z2 = llh_to_ecef_coordinate(
        longitude_deg_terminal,
        latitude_deg_terminal,
        altitude_m_terminal,
    )

    old_position_satellite = np.array([x1, y1, z1])
    old_position_terminal = np.array([x2, y2, z2])

    x2, y2, z2 = ecef_to_launch_coordinate(
        old_position_terminal,
        launch_point_longitude_deg,
        launch_point_latitude_deg,
        launch_azimuth_deg,
    )
    x1, y1, z1 = ecef_to_launch_coordinate(
        old_position_satellite,
        launch_point_longitude_deg,
        launch_point_latitude_deg,
        launch_azimuth_deg,
    )

    x2, y2, z2 = launch_to_body_coordinate(
        np.array([x2, y2, z2]),
        pitch_deg,
        yaw_deg,
        roll_deg,
    )
    x1, y1, z1 = launch_to_body_coordinate(
        np.array([x1, y1, z1]),
        pitch_deg,
        yaw_deg,
        roll_deg,
    )

    x2, y2, z2 = body_to_antenna_coordinate(
        np.array([x2, y2, z2]),
        antenna_pitch_deg,
        antenna_yaw_deg,
        antenna_roll_deg,
    )
    x1, y1, z1 = body_to_antenna_coordinate(
        np.array([x1, y1, z1]),
        antenna_pitch_deg,
        antenna_yaw_deg,
        antenna_roll_deg,
    )

    xx = x1 - x2
    yy = y1 - y2
    zz = z1 - z2

    direction_norm = math.sqrt(xx ** 2 + yy ** 2 + zz ** 2)

    angle_a_cos = max(-1.0, min(1.0, yy / direction_norm))
    angle_a = math.acos(angle_a_cos)
    # angle_b = math.atan2(xx, zz)
    angle_b_projection_norm = math.sqrt(xx ** 2 + zz ** 2)
    if angle_b_projection_norm <= 1e-10 * direction_norm:
        angle_b = 0.0
    else:
        angle_b = math.atan2(xx, zz)

    theta_cos = max(-1.0, min(1.0, xx / direction_norm))
    theta_value = math.acos(theta_cos)
    # phi_value = math.atan2(zz, yy)
    phi_projection_norm = math.sqrt(yy ** 2 + zz ** 2)
    if phi_projection_norm <= 1e-10 * direction_norm:
        phi_value = 0.0
    else:
        phi_value = math.atan2(zz, yy)

    return angle_a, angle_b, theta_value, phi_value



def calc_terminal_pattern_gain_db(
    satellite_position_llh,
    terminal_position_llh,
    launch_azimuth_deg,
    launch_point_longitude_deg,
    launch_point_latitude_deg,
    terminal_attitude,
    antenna_attitude,
    system_id,
    *,
    terminal_beam_pointing_llh,
):
    """
    根据终端侧 Pattern.csv 方向图文件读取终端天线增益。

    输入参数：
        satellite_position_llh: dict
            卫星当前 LLH 位置字典。
            格式示例：
            {
                "coordinate_type": "llh",
                "longitude_deg": 120.0,
                "latitude_deg": 30.0,
                "altitude_m": 550000.0,
            }
        terminal_position_llh: dict
            终端当前 LLH 位置字典。
            格式示例：
            {
                "coordinate_type": "llh",
                "longitude_deg": 121.0,
                "latitude_deg": 31.0,
                "altitude_m": 10000.0,
            }
        launch_azimuth_deg: float
            终端发射方位角，单位度。格式示例：0.0。
        launch_point_longitude_deg: float
            发射点经度，单位度。格式示例：121.0
        launch_point_latitude_deg: float
            发射点纬度，单位度。格式示例：31.0
        terminal_attitude: dict
            终端姿态字典。
            格式示例：
            {
                "yaw_deg": 0.0,
                "pitch_deg": 0.0,
                "roll_deg": 0.0,
            }
        antenna_attitude: dict
            天线相对终端本体坐标系的安装姿态字典。
            格式示例：
            {
                "yaw_deg": 120.0,
                "pitch_deg": 0.0,
                "roll_deg": 0.0,
            }
        system_id: str
            当前服务系统 ID。格式示例："XW"、"WB1"、"WB2"、"REL"。
        terminal_beam_pointing_llh: dict
            终端波束指向点的 LLH 位置字典。当前默认指向服务卫星。
            格式示例：
            {
                "coordinate_type": "llh",
                "longitude_deg": 120.0,
                "latitude_deg": 30.0,
                "altitude_m": 550000.0,
            }

    返回值：
        float
            终端侧方向图查表得到的相对天线增益，单位 dB。
            返回值示例：0.0。

    功能和实现思路：
        1. 计算服务卫星方向在固定终端天线坐标系中的相对向量和 angle_a；
        2. 若固定天线坐标系中的 angle_a 大于 90 度，说明信号来自天线背板方向，
           直接返回默认小增益；
        3. 根据终端波束指向构建波束坐标系，并将服务卫星方向转换到该坐标系；
        4. 在波束坐标系中计算 angle_a 和 angle_b；
        5. 把 angle_a、angle_b 转换为方向图 CSV 使用的 theta、phi；
        6. 定位 Input_Files/Terminal/Antenna_Pattern/SystemN 目录，并读取其中唯一的 CSV 文件；
        7. 按最接近的方向图网格点查表并返回对应的相对增益。
    """
    # 2026-08-21 修改：先在固定天线坐标系中计算服务卫星方向，用于保留背板约束。
    satellite_direction_antenna = calc_terminal_antenna_relative_vector(
        target_position_llh=satellite_position_llh,
        terminal_position_llh=terminal_position_llh,
        launch_azimuth_deg=launch_azimuth_deg,
        launch_point_longitude_deg=launch_point_longitude_deg,
        launch_point_latitude_deg=launch_point_latitude_deg,
        terminal_attitude=terminal_attitude,
        antenna_attitude=antenna_attitude,
    )
    antenna_angle_a, _ = calc_terminal_beam_ab_angle(
        satellite_direction_antenna,
    )

    if system_id not in SYSTEM_PATTERN_FOLDER_MAP:
        raise ValueError("Unsupported terminal pattern system_id: {}".format(system_id))

    # todo 新增了背板判断
    # 终端 pattern 模式沿用 parameter 模式的背板处理：信号来自天线背面时直接返回默认小增益。
    if antenna_angle_a > 0.5 * math.pi + TERMINAL_BACKSIDE_ANGLE_TOL_RAD:
        return TERMINAL_BACKSIDE_GAIN_DB

    # 2026-08-21 修改：服务卫星方向与终端波束指向在接口上保持独立，
    # 当前完美跟踪场景中二者为同一个位置，因此直接复用已经计算的方向向量。
    if terminal_beam_pointing_llh is satellite_position_llh:
        beam_direction_antenna = satellite_direction_antenna
    else:
        beam_direction_antenna = calc_terminal_antenna_relative_vector(
            target_position_llh=terminal_beam_pointing_llh,
            terminal_position_llh=terminal_position_llh,
            launch_azimuth_deg=launch_azimuth_deg,
            launch_point_longitude_deg=launch_point_longitude_deg,
            launch_point_latitude_deg=launch_point_latitude_deg,
            terminal_attitude=terminal_attitude,
            antenna_attitude=antenna_attitude,
        )

    beam_coordinate_system = build_terminal_beam_coordinate_system(
        beam_direction_antenna,
    )
    satellite_direction_beam = terminal_antenna_to_beam_coordinate(
        satellite_direction_antenna,
        beam_coordinate_system,
    )
    angle_a, angle_b = calc_terminal_beam_ab_angle(
        satellite_direction_beam,
    )

    # 2026-08-27 修改：复用模块加载时解析的项目根目录。
    pattern_dir = (
            _PROJECT_ROOT
            / "Input_Files"
            / "Terminal"
            / "Antenna_Pattern"
            / SYSTEM_PATTERN_FOLDER_MAP[system_id]
    )
    pattern_file = _resolve_single_pattern_csv_file(pattern_dir)

    # 2026-08-21 修改：使用终端波束坐标系中的 angle_a 和 x_B 分量确定 CSV 的 theta 半区。
    angle_a_elevation = abs(0.5 * math.pi - angle_a)
    if satellite_direction_beam[0] < 0.0:
        angle_A_for_pattern = math.pi - angle_a_elevation
    else:
        angle_A_for_pattern = angle_a_elevation
    angle_a_key = int(round(math.degrees(angle_A_for_pattern) * 10))
    # 2026-08-21 修改：使用终端波束坐标系中的 angle_b 作为 CSV 方位角。
    angle_b_for_pattern = angle_b
    if angle_b_for_pattern < 0.0:
        angle_b_for_pattern += 2.0 * math.pi
    angle_b_key = int(round(math.degrees(angle_b_for_pattern) * 10))

    # 2026-08-27 修改：从按真实 CSV 路径缓存的数值方向图中执行最近邻查表。
    return _lookup_pattern_gain_db(
        pattern_file,
        angle_a_key,
        angle_b_key,
    )


def calc_satellite_pattern_gain_db(
    satellite_position_llh,
    terminal_position_llh,
    system_id,
    beam_type,
    satellite_subtype,
    *,
    beam_center_llh,
    return_angle_details=False,
):
    """
    根据卫星侧 Pattern.csv 方向图文件读取卫星波束天线增益。

    输入参数：
        satellite_position_llh: dict
            卫星当前 LLH 位置字典。
            格式示例：
            {
                "coordinate_type": "llh",
                "longitude_deg": 120.0,
                "latitude_deg": 30.0,
                "altitude_m": 550000.0,
            }
        terminal_position_llh: dict
            终端当前 LLH 位置字典。
            格式示例：
            {
                "coordinate_type": "llh",
                "longitude_deg": 121.0,
                "latitude_deg": 31.0,
                "altitude_m": 10000.0,
            }
        beam_center_llh: dict
            当前卫星波束覆盖中心的 LLH 位置字典，用于确定波束主轴指向。
            格式示例：
            {
                "coordinate_type": "llh",
                "longitude_deg": 121.0,
                "latitude_deg": 31.0,
                "altitude_m": 10000.0,
            }
        system_id: str
            当前服务系统 ID。格式示例："XW"、"WB1"、"WB2"、"REL"。
        beam_type: str
            卫星波束类型。格式示例："service"。
        satellite_subtype: str
            卫星子类型。格式示例："Polar"、"Tilted"、"geo"。
        return_angle_details: bool
            是否同时返回卫星波束坐标系角度和方向图查询角度。
            格式示例：True、False。默认值：False。

    返回值：
        float 或 tuple
            默认返回卫星侧方向图查表得到的相对天线增益，单位 dB。
            返回值示例：-10.13。
            当 return_angle_details=True 时，返回 `(gain_db, angle_details)`；
            angle_details 格式示例：
            {"angle_c_deg": 10.93, "angle_d_deg": 90.0,
             "pattern_theta_deg": 79.07, "pattern_phi_deg": 90.0}。

    功能和实现思路：
        1. 分别计算波束覆盖中心方向和终端方向在卫星 LCS 中的相对向量；
        2. 以覆盖中心方向为 `X_B` 轴，并根据卫星 LCS 的 `+Y_L` 轴构建波束坐标系；
        3. 将终端方向从卫星 LCS 转换到波束坐标系，并计算波束坐标系中的 C、D 角；
        4. 在本函数中把 C、D 角转换为方向图 CSV 使用的 theta、phi 角；
        5. 定位 Input_Files/System/SystemN/{satellite_subtype}/{beam_type}/Antenna_Pattern 目录，
           并读取其中唯一的 CSV 文件；
        6. 按最接近的方向图网格点查表并返回对应的相对增益。
    """
    # 2026-08-02 修改：根据波束覆盖中心构建波束坐标系，并在该坐标系中计算终端方向。
    beam_direction_lcs = calc_satellite_lcs_relative_vector(
        satellite_position_llh,
        beam_center_llh,
    )
    terminal_direction_lcs = calc_satellite_lcs_relative_vector(
        satellite_position_llh,
        terminal_position_llh,
    )
    beam_coordinate_system = build_satellite_beam_coordinate_system(
        beam_direction_lcs,
    )
    terminal_direction_beam = satellite_lcs_to_beam_coordinate(
        terminal_direction_lcs,
        beam_coordinate_system,
    )
    angle_c, angle_d = calc_satellite_beam_cd_angle(
        terminal_direction_beam,
    )

    if system_id not in SYSTEM_PATTERN_FOLDER_MAP:
        raise ValueError("Unsupported satellite pattern system_id: {}".format(system_id))
    if beam_type not in BEAM_PATTERN_FOLDER_MAP:
        raise ValueError("Unsupported satellite pattern beam_type: {}".format(beam_type))
    if satellite_subtype not in SATELLITE_PATTERN_FOLDER_MAP:
        raise ValueError("Unsupported satellite pattern subtype: {}".format(satellite_subtype))

    # 2026-08-27 修改：复用模块加载时解析的项目根目录。
    pattern_dir = (
            _PROJECT_ROOT
            / "Input_Files"
            / "System"
            / SYSTEM_PATTERN_FOLDER_MAP[system_id]
            / SATELLITE_PATTERN_FOLDER_MAP[satellite_subtype]
            / BEAM_PATTERN_FOLDER_MAP[beam_type]
            / "Antenna_Pattern"
    )
    pattern_file = _resolve_single_pattern_csv_file(pattern_dir)

    # 2026-08-02 修改：使用波束坐标系中的 C 角和 z_B 分量确定 CSV 的 theta 半区。
    angle_c_elevation = abs(0.5 * math.pi - angle_c)
    if terminal_direction_beam[2] < 0.0:
        angle_C_for_pattern = math.pi - angle_c_elevation
    else:
        angle_C_for_pattern = angle_c_elevation
    angle_c_key = int(round(math.degrees(angle_C_for_pattern) * 10))
    # 2026-08-02 修改：使用波束坐标系中的 D 角作为 CSV 方位角。
    angle_d_for_pattern = angle_d
    if angle_d_for_pattern < 0.0:
        angle_d_for_pattern += 2.0 * math.pi
    angle_d_key = int(round(math.degrees(angle_d_for_pattern) * 10))

    # 2026-08-27 修改：从按真实 CSV 路径缓存的数值方向图中执行最近邻查表。
    gain_db = _lookup_pattern_gain_db(
        pattern_file,
        angle_c_key,
        angle_d_key,
    )

    # 2026-08-17 修改：按需返回卫星侧 Pattern 增益计算使用的四个角度中间量。
    if return_angle_details:
        return gain_db, {
            "angle_c_deg": math.degrees(angle_c),
            "angle_d_deg": math.degrees(angle_d),
            "pattern_theta_deg": math.degrees(angle_C_for_pattern),
            "pattern_phi_deg": math.degrees(angle_d_for_pattern),
        }
    return gain_db


__all__ = [
    "calc_satellite_tx_bf_gain_db",
    "calc_terminal_rx_bf_gain_db",
    "calc_satellite_lcs_angle",
    "calculate_azimuth_elevation_in_satellite_lcs",
    "llh_to_ecef_coordinate",
    "gcs_to_lcs_coordinate",
    # 2026-08-02 修改：公开卫星波束坐标系相关的坐标和角度计算函数。
    "calc_satellite_lcs_relative_vector",
    "build_satellite_beam_coordinate_system",
    "satellite_lcs_to_beam_coordinate",
    "calc_satellite_beam_cd_angle",
    "calc_terminal_lcs_angle",
    "ecef_to_launch_coordinate",
    "launch_to_body_coordinate",
    "calculate_azimuth_elevation_in_terminal_lcs",
    # 2026-08-21 修改：公开终端波束坐标系相关的坐标和角度计算函数。
    "calc_terminal_antenna_relative_vector",
    "build_terminal_beam_coordinate_system",
    "terminal_antenna_to_beam_coordinate",
    "calc_terminal_beam_ab_angle",
    "calc_terminal_pattern_gain_db",
    "calc_satellite_pattern_gain_db",
]
