# -*- coding: utf-8 -*-
"""
doppler.py

当前文件实现系统级卫星通信仿真中的一阶几何多普勒频移计算。

计算约定：
1. 所有位置和参与频移计算的速度最终统一到 ECEF 坐标系；
2. 链路方向由发送端和接收端决定，不由卫星或终端的节点类型决定；
3. 多普勒频移定义为 ``接收频率 - 标称载波频率``；
4. 接近时频移为正，远离时频移为负；
5. 光速与现有链路预算模块保持一致，取 300000000.0 m/s；
6. 当前仅考虑一阶几何多普勒，不考虑相对论修正、振荡器频偏、
   频率预补偿和传播时延效应。

Python 版本：3.8
"""

import math
from numbers import Real
from typing import Dict, Sequence, Union

import numpy as np

from Simulation_Analysis.models.channel import LIGHT_SPEED_M_S


# todo start: 多普勒频移计算 - 阶段1新增纯计算模型

Vector3Input = Union[Sequence[float], np.ndarray]


def _normalize_finite_real(value, parameter_name):
    """
    校验并返回有限实数。

    输入参数：
        value:
            待校验的数值。
            格式示例：120.0、-35.5、100

        parameter_name: str
            参数名称，用于生成错误信息。
            格式示例："carrier_frequency_hz"

    返回值：
        float
            转换后的有限浮点数。
            格式示例：120.0

    功能和实现思路：
        1. 显式排除 bool；
        2. 仅接受实数类型；
        3. 转换为 float 后检查是否为有限值；
        4. 校验通过后返回标准化结果。
    """
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, Real):
        raise ValueError("{} 必须为有限实数。".format(parameter_name))

    normalized_value = float(value)
    if not math.isfinite(normalized_value):
        raise ValueError("{} 必须为有限实数。".format(parameter_name))
    return normalized_value


def _normalize_vector3(vector, parameter_name):
    """
    校验并返回三维有限实数向量。

    输入参数：
        vector: Sequence[float] 或 numpy.ndarray
            待校验的三维向量。
            格式示例：[1000.0, 2000.0, 3000.0]

        parameter_name: str
            参数名称，用于生成错误信息。
            格式示例："transmitter_position_ecef_m"

    返回值：
        numpy.ndarray
            shape 为 (3,) 且 dtype 为 float 的向量。
            格式示例：np.array([1000.0, 2000.0, 3000.0])

    功能和实现思路：
        1. 将输入转换为对象数组并检查 shape 是否为 (3,)；
        2. 逐分量复用有限实数校验；
        3. 返回便于后续向量运算的 float 数组。
    """
    if isinstance(vector, (str, bytes)):
        raise ValueError("{} 必须为三维有限实数向量。".format(parameter_name))

    try:
        raw_vector = np.asarray(vector, dtype=object)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            "{} 必须为三维有限实数向量。".format(parameter_name)
        ) from exc

    if raw_vector.shape != (3,):
        raise ValueError("{} 的 shape 必须为 (3,)。".format(parameter_name))

    return np.array(
        [
            _normalize_finite_real(component, "{}[{}]".format(parameter_name, index))
            for index, component in enumerate(raw_vector)
        ],
        dtype=float,
    )


def launch_velocity_to_ecef_m_s(
    velocity_launch_m_s: Vector3Input,
    launch_longitude_deg: float,
    launch_latitude_deg: float,
    launch_azimuth_deg: float,
) -> np.ndarray:
    """
    将固定发射坐标系中的速度向量转换到 ECEF 坐标系。

    输入参数：
        velocity_launch_m_s: Sequence[float] 或 numpy.ndarray
            发射坐标系中的速度分量，依次为 X、Y、Z，单位 m/s。
            格式示例：[200.0, 5.0, -2.0]

        launch_longitude_deg: float
            固定发射点经度，单位度。
            格式示例：121.0

        launch_latitude_deg: float
            固定发射点纬度，单位度。
            格式示例：31.0

        launch_azimuth_deg: float
            固定发射方位角，正北为 0 度，在当地水平面内顺时针为正。
            格式示例：45.0

    返回值：
        numpy.ndarray
            ECEF 坐标系中的三维速度向量，单位 m/s。
            格式示例：np.array([120.5, -83.2, 140.7])

    功能和实现思路：
        1. 按现有终端天线增益代码的坐标定义构造东、北、上单位向量；
        2. 构造发射坐标系 X、Y、Z 轴在 ECEF 中的单位向量，其中
           X 轴指向发射方位、Y 轴垂直向上、Z 轴等于 X 轴叉乘 Y 轴；
        3. 现有 ECEF 到发射系的旋转矩阵以三个发射系轴为行向量；
        4. 使用该旋转矩阵的转置将发射系速度转换到 ECEF；
        5. 速度是自由向量，且当前发射坐标系相对 ECEF 固定，因此不做
           原点平移，也不添加原点速度项或坐标系角速度项。

    说明：
        本函数是独立新增函数，不调用或修改现有坐标系转换函数。
    """
    velocity_launch = _normalize_vector3(
        velocity_launch_m_s,
        "velocity_launch_m_s",
    )
    longitude_rad = math.radians(
        _normalize_finite_real(launch_longitude_deg, "launch_longitude_deg")
    )
    latitude_rad = math.radians(
        _normalize_finite_real(launch_latitude_deg, "launch_latitude_deg")
    )
    launch_azimuth_rad = math.radians(
        _normalize_finite_real(launch_azimuth_deg, "launch_azimuth_deg")
    )

    east_axis_ecef = np.array(
        [-math.sin(longitude_rad), math.cos(longitude_rad), 0.0],
        dtype=float,
    )
    north_axis_ecef = np.array(
        [
            -math.sin(latitude_rad) * math.cos(longitude_rad),
            -math.sin(latitude_rad) * math.sin(longitude_rad),
            math.cos(latitude_rad),
        ],
        dtype=float,
    )
    up_axis_ecef = np.array(
        [
            math.cos(latitude_rad) * math.cos(longitude_rad),
            math.cos(latitude_rad) * math.sin(longitude_rad),
            math.sin(latitude_rad),
        ],
        dtype=float,
    )

    launch_x_axis_ecef = (
        math.cos(launch_azimuth_rad) * north_axis_ecef
        + math.sin(launch_azimuth_rad) * east_axis_ecef
    )
    launch_y_axis_ecef = up_axis_ecef
    launch_z_axis_ecef = np.cross(launch_x_axis_ecef, launch_y_axis_ecef)

    ecef_to_launch_rotation_matrix = np.array(
        [
            launch_x_axis_ecef,
            launch_y_axis_ecef,
            launch_z_axis_ecef,
        ],
        dtype=float,
    )
    return np.dot(ecef_to_launch_rotation_matrix.T, velocity_launch)


def calculate_range_rate_m_s(
    transmitter_position_ecef_m: Vector3Input,
    transmitter_velocity_ecef_m_s: Vector3Input,
    receiver_position_ecef_m: Vector3Input,
    receiver_velocity_ecef_m_s: Vector3Input,
) -> float:
    """
    计算发送端与接收端之间的瞬时距离变化率。

    输入参数：
        transmitter_position_ecef_m: Sequence[float] 或 numpy.ndarray
            发送端 ECEF 位置，单位 m。
            格式示例：[6871000.0, 0.0, 0.0]

        transmitter_velocity_ecef_m_s: Sequence[float] 或 numpy.ndarray
            发送端 ECEF 速度，单位 m/s。
            格式示例：[0.0, 7500.0, 0.0]

        receiver_position_ecef_m: Sequence[float] 或 numpy.ndarray
            接收端 ECEF 位置，单位 m。
            格式示例：[6371000.0, 0.0, 0.0]

        receiver_velocity_ecef_m_s: Sequence[float] 或 numpy.ndarray
            接收端 ECEF 速度，单位 m/s。
            格式示例：[0.0, 0.0, 0.0]

    返回值：
        float
            距离变化率，单位 m/s。
            格式示例：-100.0

    功能和实现思路：
        1. 按 ``receiver - transmitter`` 构造视线向量；
        2. 将视线向量归一化为发送端指向接收端的单位向量；
        3. 按 ``receiver_velocity - transmitter_velocity`` 构造相对速度；
        4. 计算相对速度在视线方向上的投影；
        5. 返回值为正表示距离增大，返回值为负表示距离减小。
    """
    transmitter_position = _normalize_vector3(
        transmitter_position_ecef_m,
        "transmitter_position_ecef_m",
    )
    transmitter_velocity = _normalize_vector3(
        transmitter_velocity_ecef_m_s,
        "transmitter_velocity_ecef_m_s",
    )
    receiver_position = _normalize_vector3(
        receiver_position_ecef_m,
        "receiver_position_ecef_m",
    )
    receiver_velocity = _normalize_vector3(
        receiver_velocity_ecef_m_s,
        "receiver_velocity_ecef_m_s",
    )

    line_of_sight_vector = receiver_position - transmitter_position
    distance_m = float(np.linalg.norm(line_of_sight_vector))
    if distance_m == 0.0:
        raise ValueError("发送端和接收端的 ECEF 位置不能重合。")

    line_of_sight_unit_vector = line_of_sight_vector / distance_m
    relative_velocity = receiver_velocity - transmitter_velocity
    return float(np.dot(relative_velocity, line_of_sight_unit_vector))


def calculate_doppler_shift_hz(
    carrier_frequency_hz: float,
    range_rate_m_s: float,
) -> float:
    """
    根据载波频率和距离变化率计算一阶几何多普勒频移。

    输入参数：
        carrier_frequency_hz: float
            链路标称载波频率，单位 Hz，必须大于 0。
            格式示例：20000000000.0

        range_rate_m_s: float
            收发端距离变化率，单位 m/s；正值表示远离，负值表示接近。
            格式示例：-100.0

    返回值：
        float
            有符号多普勒频移，单位 Hz，定义为接收频率减去标称载频。
            格式示例：6666.666666666667

    功能和实现思路：
        1. 校验载波频率和距离变化率；
        2. 使用 ``-(carrier_frequency / LIGHT_SPEED_M_S) * range_rate``
           计算一阶几何多普勒频移；
        3. 接近时返回正值，远离时返回负值。
    """
    normalized_frequency_hz = _normalize_finite_real(
        carrier_frequency_hz,
        "carrier_frequency_hz",
    )
    if normalized_frequency_hz <= 0.0:
        raise ValueError("carrier_frequency_hz 必须大于 0。")

    normalized_range_rate_m_s = _normalize_finite_real(
        range_rate_m_s,
        "range_rate_m_s",
    )
    return -(
        normalized_frequency_hz / LIGHT_SPEED_M_S
    ) * normalized_range_rate_m_s


def calculate_geometric_doppler(
    transmitter_position_ecef_m: Vector3Input,
    transmitter_velocity_ecef_m_s: Vector3Input,
    receiver_position_ecef_m: Vector3Input,
    receiver_velocity_ecef_m_s: Vector3Input,
    carrier_frequency_hz: float,
) -> Dict[str, float]:
    """
    一次性计算指定单向链路的距离变化率和多普勒频移。

    输入参数：
        transmitter_position_ecef_m: Sequence[float] 或 numpy.ndarray
            发送端 ECEF 位置，单位 m。
            格式示例：[6871000.0, 0.0, 0.0]

        transmitter_velocity_ecef_m_s: Sequence[float] 或 numpy.ndarray
            发送端 ECEF 速度，单位 m/s。
            格式示例：[0.0, 7500.0, 0.0]

        receiver_position_ecef_m: Sequence[float] 或 numpy.ndarray
            接收端 ECEF 位置，单位 m。
            格式示例：[6371000.0, 0.0, 0.0]

        receiver_velocity_ecef_m_s: Sequence[float] 或 numpy.ndarray
            接收端 ECEF 速度，单位 m/s。
            格式示例：[0.0, 0.0, 0.0]

        carrier_frequency_hz: float
            当前链路实际服务波束的标称载波频率，单位 Hz。
            格式示例：20000000000.0

    返回值：
        Dict[str, float]
            包含距离变化率和有符号多普勒频移的字典。
            格式示例：
            {
                "range_rate_m_s": -100.0,
                "doppler_shift_hz": 6666.666666666667,
            }

    功能和实现思路：
        1. 调用 ``calculate_range_rate_m_s()``，按发送端和接收端计算
           当前单向链路的距离变化率；
        2. 调用 ``calculate_doppler_shift_hz()``，使用当前链路实际载频
           计算有符号多普勒频移；
        3. 将两个结果统一返回，供后续场景编排层写入终端属性。
    """
    range_rate_m_s = calculate_range_rate_m_s(
        transmitter_position_ecef_m=transmitter_position_ecef_m,
        transmitter_velocity_ecef_m_s=transmitter_velocity_ecef_m_s,
        receiver_position_ecef_m=receiver_position_ecef_m,
        receiver_velocity_ecef_m_s=receiver_velocity_ecef_m_s,
    )
    doppler_shift_hz = calculate_doppler_shift_hz(
        carrier_frequency_hz=carrier_frequency_hz,
        range_rate_m_s=range_rate_m_s,
    )
    return {
        "range_rate_m_s": range_rate_m_s,
        "doppler_shift_hz": doppler_shift_hz,
    }


# todo end: 多普勒频移计算 - 阶段1新增纯计算模型
