# -*- coding: utf-8 -*-
"""
GEO 卫星抛物面天线增益计算模块。

# 2026-07-22 修改：阶段一新增本文件。
# 2026-07-22 修改：恢复校验与标准化私有函数，缩短核心公式函数的阅读路径。

本模块独立实现 WGS84 坐标转换、离轴角计算和 Airy 方向图计算，
不依赖 utils/tool.py 或 phased_array_gain.py。
"""

import math
from typing import Any, Dict, Sequence, Tuple

from scipy.special import jv


# =============================================================================
# 2026-07-22 修改：阶段一新增 WGS84 与抛物面方向图常量。
# =============================================================================
WGS84_A_M = 6378137.0
WGS84_F = 1.0 / 298.257223563
WGS84_E2 = WGS84_F * (2.0 - WGS84_F)
SPEED_OF_LIGHT_M_S = 3.0e8
HALF_PI_RAD = 0.5 * math.pi
AIRY_ARGUMENT_EPS = 1.0e-12
COSINE_ALIGNMENT_EPS = 1.0e-15


# =============================================================================
# 2026-07-22 修改：阶段一恢复输入校验和参数标准化私有函数。
# =============================================================================
def _validate_finite_real(value: Any, field_name: str) -> float:
    """
    校验并标准化有限实数。

    输入参数：
        value: Any
            待校验数值。格式示例：20.0、20000000000.0。
        field_name: str
            字段名称，用于异常信息。格式示例："frequency_hz"。

    返回值：
        float
            标准化后的有限浮点数。格式示例：20000000000.0。

    功能：
        拒绝布尔值、不可转换数值、NaN 和无穷值。

    实现思路：
        先排除 bool，再执行 float 转换，最后使用 math.isfinite 校验。
    """
    if isinstance(value, bool):
        raise ValueError("{} must be a finite real number.".format(field_name))

    try:
        normalized_value = float(value)
    except (TypeError, ValueError):
        raise ValueError("{} must be a finite real number.".format(field_name))

    if not math.isfinite(normalized_value):
        raise ValueError("{} must be a finite real number.".format(field_name))
    return normalized_value


def _validate_positive_real(value: Any, field_name: str) -> float:
    """
    校验并标准化正的有限实数。

    输入参数：
        value: Any
            待校验数值。格式示例：0.225、20000000000.0。
        field_name: str
            字段名称，用于异常信息。格式示例："aperture_radius_m"。

    返回值：
        float
            标准化后的正浮点数。格式示例：0.225。

    功能：
        用于校验频率、抛物面孔径半径等必须大于 0 的参数。

    实现思路：
        复用有限实数校验，再要求结果严格大于 0。
    """
    normalized_value = _validate_finite_real(value, field_name)
    if normalized_value <= 0.0:
        raise ValueError("{} must be greater than 0.".format(field_name))
    return normalized_value


def _validate_nonnegative_real(value: Any, field_name: str) -> float:
    """
    校验并标准化非负有限实数。

    输入参数：
        value: Any
            待校验数值。格式示例：80.0、300.0。
        field_name: str
            字段名称，用于异常信息。格式示例："max_pattern_attenuation_db"。

    返回值：
        float
            标准化后的非负浮点数。格式示例：80.0。

    功能：
        用于校验最大方向图衰减等允许为 0、但不允许为负的参数。

    实现思路：
        复用有限实数校验，再要求结果大于或等于 0。
    """
    normalized_value = _validate_finite_real(value, field_name)
    if normalized_value < 0.0:
        raise ValueError("{} must be greater than or equal to 0.".format(field_name))
    return normalized_value


def _validate_llh_position(position_llh: Dict[str, Any], position_name: str) -> None:
    """
    校验 LLH 位置字典。

    输入参数：
        position_llh: dict
            LLH 位置字典。格式示例：
            {
                "coordinate_type": "llh",
                "longitude_deg": 110.0,
                "latitude_deg": 0.0,
                "altitude_m": 35786000.0,
            }
        position_name: str
            位置名称，用于异常信息。格式示例："satellite_position_llh"。

    返回值：
        None

    功能：
        确认位置字典包含经度、纬度和高度，且数值符合基本地理范围。

    实现思路：
        校验字典类型和必需键；若提供 coordinate_type，则要求其为 "llh"；
        再校验经纬度和高度均为有限数值，并限制纬度在 [-90, 90]。
    """
    if not isinstance(position_llh, dict):
        raise ValueError("{} must be an LLH position dict.".format(position_name))

    required_keys = ("longitude_deg", "latitude_deg", "altitude_m")
    missing_keys = [key for key in required_keys if key not in position_llh]
    if missing_keys:
        raise ValueError(
            "{} is missing required keys: {}.".format(
                position_name,
                ", ".join(missing_keys),
            )
        )

    coordinate_type = position_llh.get("coordinate_type")
    if coordinate_type is not None and coordinate_type != "llh":
        raise ValueError("{} must use coordinate_type 'llh'.".format(position_name))

    _validate_finite_real(position_llh["longitude_deg"], "{}.longitude_deg".format(position_name))
    latitude_deg = _validate_finite_real(
        position_llh["latitude_deg"],
        "{}.latitude_deg".format(position_name),
    )
    _validate_finite_real(position_llh["altitude_m"], "{}.altitude_m".format(position_name))

    if latitude_deg < -90.0 or latitude_deg > 90.0:
        raise ValueError("{}.latitude_deg must be within [-90, 90].".format(position_name))


def _validate_vector_ecef(vector_ecef: Sequence[Any], vector_name: str) -> Tuple[float, float, float]:
    """
    校验并标准化三维 ECEF 向量。

    输入参数：
        vector_ecef: sequence
            三维 ECEF 向量，单位为 m。格式示例：
            (1200000.0, -530000.0, 680000.0)。
        vector_name: str
            向量名称，用于异常信息。格式示例："boresight_vector_ecef"。

    返回值：
        tuple[float, float, float]
            标准化后的三维向量。格式示例：
            (1200000.0, -530000.0, 680000.0)。

    功能：
        确保离轴角计算只接收长度为 3 且元素有限的数值序列。

    实现思路：
        检查序列长度，再逐项执行有限实数标准化。
    """
    if isinstance(vector_ecef, (str, bytes)) or not isinstance(vector_ecef, Sequence):
        raise ValueError("{} must be a three-dimensional sequence.".format(vector_name))
    if len(vector_ecef) != 3:
        raise ValueError("{} must contain exactly three values.".format(vector_name))

    return (
        _validate_finite_real(vector_ecef[0], "{}[0]".format(vector_name)),
        _validate_finite_real(vector_ecef[1], "{}[1]".format(vector_name)),
        _validate_finite_real(vector_ecef[2], "{}[2]".format(vector_name)),
    )


def _get_parabolic_pattern_params(
    parabolic_pattern_params: Dict[str, Any],
) -> Tuple[float, float]:
    """
    读取并校验抛物面方向图参数。

    输入参数：
        parabolic_pattern_params: dict
            抛物面方向图参数。格式示例：
            {
                "aperture_radius_m": 0.225,
                "max_pattern_attenuation_db": 80.0,
            }

    返回值：
        tuple[float, float]
            (孔径半径m, 最大方向图衰减dB)。格式示例：(0.225, 80.0)。

    功能：
        为抛物面相对增益计算提供经过校验的统一参数。

    实现思路：
        检查字典类型和必需键；孔径半径要求为正，最大方向图衰减要求非负。
    """
    if not isinstance(parabolic_pattern_params, dict):
        raise ValueError("parabolic_pattern_params must be a dict.")

    required_keys = ("aperture_radius_m", "max_pattern_attenuation_db")
    missing_keys = [key for key in required_keys if key not in parabolic_pattern_params]
    if missing_keys:
        raise ValueError(
            "parabolic_pattern_params is missing required keys: {}.".format(
                ", ".join(missing_keys)
            )
        )

    aperture_radius_m = _validate_positive_real(
        parabolic_pattern_params["aperture_radius_m"],
        "parabolic_pattern_params['aperture_radius_m']",
    )
    max_pattern_attenuation_db = _validate_nonnegative_real(
        parabolic_pattern_params["max_pattern_attenuation_db"],
        "parabolic_pattern_params['max_pattern_attenuation_db']",
    )
    return aperture_radius_m, max_pattern_attenuation_db


def llh_to_ecef_coordinate(position_llh: Dict[str, Any]) -> Tuple[float, float, float]:
    """
    将 LLH 位置转换为 WGS84 ECEF 坐标。

    输入参数：
        position_llh: dict
            LLH 位置字典。格式示例：
            {
                "coordinate_type": "llh",
                "longitude_deg": 110.0,
                "latitude_deg": 0.0,
                "altitude_m": 35786000.0,
            }

    返回值：
        tuple[float, float, float]
            ECEF 坐标，单位为 m。格式示例：
            (-14578314.0, 40057610.0, 0.0)。

    功能：
        为抛物面天线主轴和实际链路方向计算提供统一的 ECEF 坐标。

    实现思路：
        先校验 LLH 字典；使用 WGS84 长半轴与第一偏心率平方，计算卯酉圈
        曲率半径后，按标准椭球公式计算 X、Y、Z。
    """
    _validate_llh_position(position_llh, "position_llh")

    longitude_rad = math.radians(float(position_llh["longitude_deg"]))
    latitude_rad = math.radians(float(position_llh["latitude_deg"]))
    altitude_m = float(position_llh["altitude_m"])
    sin_latitude = math.sin(latitude_rad)
    cos_latitude = math.cos(latitude_rad)
    prime_vertical_radius_m = WGS84_A_M / math.sqrt(
        1.0 - WGS84_E2 * sin_latitude * sin_latitude
    )

    x_m = (prime_vertical_radius_m + altitude_m) * cos_latitude * math.cos(longitude_rad)
    y_m = (prime_vertical_radius_m + altitude_m) * cos_latitude * math.sin(longitude_rad)
    z_m = (
        prime_vertical_radius_m * (1.0 - WGS84_E2) + altitude_m
    ) * sin_latitude
    return x_m, y_m, z_m


def calc_off_axis_angle_rad(
    boresight_vector_ecef: Sequence[Any],
    target_vector_ecef: Sequence[Any],
) -> float:
    """
    计算抛物面天线主轴与实际链路方向之间的离轴角。

    输入参数：
        boresight_vector_ecef: sequence
            天线主轴 ECEF 向量。格式示例：
            (1200000.0, -530000.0, 680000.0)。
        target_vector_ecef: sequence
            指向通信目标的 ECEF 向量。格式示例：
            (1180000.0, -560000.0, 700000.0)。

    返回值：
        float
            离轴角，单位为 rad，范围为 [0, pi]。格式示例：0.034906585。

    功能：
        计算 Airy 方向图所需的离轴角 theta。

    实现思路：
        先校验两个向量；直接计算两者模长和点积，随后将余弦值截断到 [-1, 1]
        并调用 acos。完全同向时使用极小共线容差返回精确零离轴角。
    """
    boresight_x, boresight_y, boresight_z = _validate_vector_ecef(
        boresight_vector_ecef,
        "boresight_vector_ecef",
    )
    target_x, target_y, target_z = _validate_vector_ecef(
        target_vector_ecef,
        "target_vector_ecef",
    )

    boresight_norm_m = math.sqrt(
        boresight_x * boresight_x
        + boresight_y * boresight_y
        + boresight_z * boresight_z
    )
    target_norm_m = math.sqrt(
        target_x * target_x + target_y * target_y + target_z * target_z
    )
    if boresight_norm_m <= 0.0 or target_norm_m <= 0.0:
        raise ValueError("boresight vector and target vector must not be zero vectors.")

    cosine_value = (
        boresight_x * target_x
        + boresight_y * target_y
        + boresight_z * target_z
    ) / (boresight_norm_m * target_norm_m)
    cosine_value = min(1.0, max(-1.0, cosine_value))

    # 2026-07-22 修改：阶段一新增共线容差，消除相同方向的浮点伪离轴角。
    if cosine_value >= 1.0 - COSINE_ALIGNMENT_EPS:
        return 0.0
    return math.acos(cosine_value)


def calc_parabolic_relative_gain_db(
    off_axis_angle_rad: Any,
    frequency_hz: Any,
    parabolic_pattern_params: Dict[str, Any],
) -> float:
    """
    计算均匀照明圆孔径抛物面天线的相对方向图增益。

    输入参数：
        off_axis_angle_rad: float
            主轴与实际链路方向的离轴角，单位为 rad。格式示例：0.017453293。
        frequency_hz: float
            当前链路频率，单位为 Hz。格式示例：20000000000.0。
        parabolic_pattern_params: dict
            抛物面方向图参数。格式示例：
            {
                "aperture_radius_m": 0.225,
                "max_pattern_attenuation_db": 80.0,
            }

    返回值：
        float
            相对峰值增益，单位为 dB，范围为
            [-max_pattern_attenuation_db, 0]。格式示例：-3.01。

    功能：
        按 Airy 功率方向图计算由离轴角产生的增益衰减，不包含峰值增益。

    实现思路：
        先校验离轴角、频率和方向图参数；根据 u = 2*pi*f*a*sin(theta)/c
        计算贝塞尔函数项；u 接近 0 时使用极限；后半球和零点按最大衰减限幅。
    """
    angle_rad = _validate_finite_real(off_axis_angle_rad, "off_axis_angle_rad")
    if angle_rad < 0.0 or angle_rad > math.pi:
        raise ValueError("off_axis_angle_rad must be within [0, pi].")

    frequency_hz = _validate_positive_real(frequency_hz, "frequency_hz")
    aperture_radius_m, max_pattern_attenuation_db = _get_parabolic_pattern_params(
        parabolic_pattern_params
    )

    # 2026-07-22 修改：阶段一新增后半球保护，避免 sin(pi) 形成伪主瓣。
    if angle_rad >= HALF_PI_RAD:
        return -max_pattern_attenuation_db

    airy_argument = (
        2.0
        * math.pi
        * frequency_hz
        * aperture_radius_m
        * math.sin(angle_rad)
        / SPEED_OF_LIGHT_M_S
    )

    # 2026-07-22 修改：阶段一新增 u -> 0 的 Airy 函数极限处理。
    if abs(airy_argument) <= AIRY_ARGUMENT_EPS:
        return 0.0

    bessel_ratio = 2.0 * float(jv(1, airy_argument)) / airy_argument
    relative_power = bessel_ratio * bessel_ratio

    # 2026-07-22 修改：阶段一新增 Bessel 零点和非有限值保护。
    if not math.isfinite(relative_power) or relative_power <= 0.0:
        return -max_pattern_attenuation_db

    relative_gain_db = 10.0 * math.log10(relative_power)
    if not math.isfinite(relative_gain_db):
        return -max_pattern_attenuation_db
    return max(-max_pattern_attenuation_db, min(0.0, relative_gain_db))


def calc_satellite_parabolic_gain_db(
    satellite_position_llh: Dict[str, Any],
    terminal_position_llh: Dict[str, Any],
    beam_center_llh: Dict[str, Any],
    parabolic_pattern_params: Dict[str, Any],
    frequency_hz: Any,
    peak_gain_db: Any,
) -> float:
    """
    计算 GEO 卫星抛物面天线在当前终端方向上的绝对增益。

    输入参数：
        satellite_position_llh: dict
            GEO 卫星 LLH 位置。格式示例：
            {"longitude_deg": 110.0, "latitude_deg": 0.0, "altitude_m": 35786000.0}。
        terminal_position_llh: dict
            当前通信终端 LLH 位置。格式示例：
            {"longitude_deg": 105.0, "latitude_deg": 30.0, "altitude_m": 0.0}。
        beam_center_llh: dict
            波束覆盖中心 LLH 位置。格式示例：
            {"longitude_deg": 105.0, "latitude_deg": 30.0, "altitude_m": 0.0}。
        parabolic_pattern_params: dict
            抛物面方向图参数。格式示例：
            {"aperture_radius_m": 0.225, "max_pattern_attenuation_db": 80.0}。
        frequency_hz: float
            当前链路频率，单位为 Hz。格式示例：20000000000.0。
        peak_gain_db: float
            抛物面天线峰值增益，单位为 dBi。格式示例：44.2611。

    返回值：
        float
            当前终端方向上的绝对天线增益，单位为 dBi。格式示例：41.2511。

    功能：
        使用“卫星 -> 覆盖中心”确定抛物面主轴，使用“卫星 -> 终端”确定
        实际链路方向，并在峰值增益上叠加 Airy 相对方向图增益。

    实现思路：
        将三个位置转换为 ECEF，直接构造主轴和目标向量；计算离轴角和相对
        增益，最后执行 peak_gain_db + relative_gain_db。
    """
    peak_gain_db = _validate_finite_real(peak_gain_db, "peak_gain_db")
    satellite_ecef = llh_to_ecef_coordinate(satellite_position_llh)
    terminal_ecef = llh_to_ecef_coordinate(terminal_position_llh)
    beam_center_ecef = llh_to_ecef_coordinate(beam_center_llh)

    boresight_vector_ecef = (
        beam_center_ecef[0] - satellite_ecef[0],
        beam_center_ecef[1] - satellite_ecef[1],
        beam_center_ecef[2] - satellite_ecef[2],
    )
    target_vector_ecef = (
        terminal_ecef[0] - satellite_ecef[0],
        terminal_ecef[1] - satellite_ecef[1],
        terminal_ecef[2] - satellite_ecef[2],
    )
    off_axis_angle_rad = calc_off_axis_angle_rad(
        boresight_vector_ecef,
        target_vector_ecef,
    )
    relative_gain_db = calc_parabolic_relative_gain_db(
        off_axis_angle_rad,
        frequency_hz,
        parabolic_pattern_params,
    )
    return peak_gain_db + relative_gain_db


__all__ = [
    "llh_to_ecef_coordinate",
    "calc_off_axis_angle_rad",
    "calc_parabolic_relative_gain_db",
    "calc_satellite_parabolic_gain_db",
]
