# -*- coding: utf-8 -*-
"""
deviation_model.py
=========

用于生成姿态偏差和波束跟踪偏差的轻量工具模块。

当前版本的定位：
    1. 只负责根据 seed 和业务 key 生成可复现的随机偏差；
    2. 不保存任何仿真状态；
    3. 不读取 analysis_config.py；
    4. 不直接修改终端或波束对象。

Python 版本：
    Python 3.8
"""

from __future__ import annotations

import hashlib
import math
import random
from typing import Any, Dict, Tuple


def make_deterministic_rng(seed: Any, *key_parts: Any) -> random.Random:
    """
    输入参数：
    - `seed`: Any
      全局随机种子，通常来自 analysis_config.deviation_random_seed。
      格式示例：
      `20260623`

    - `key_parts`: tuple[Any, ...]
      用于区分不同随机偏差样本的业务 key。
      格式示例：
      `("attitude", 15, "Flying_Terminal_0")`
      `("tracking", 15, "Flying_Terminal_0", "LEO_Polar_0_0_TxBeam_0")`

    返回值：
    - `random.Random`
      使用局部 seed 初始化后的随机数生成器。
      格式示例：
      `random.Random(123456789)`

    功能：
    - 根据全局 seed 和业务 key 创建一个确定性的局部随机数生成器。
    - 相同输入会得到相同随机序列，不依赖全局随机数调用顺序。

    实现思路：
    1. 将 seed 和 key_parts 转换为稳定字符串；
    2. 使用 sha256 计算摘要；
    3. 取摘要前 8 字节转换为整数，作为 local_seed；
    4. 使用 local_seed 创建 random.Random 对象。
    """
    key_text = "|".join(str(part) for part in (seed,) + key_parts)
    digest = hashlib.sha256(key_text.encode("utf-8")).digest()
    local_seed = int.from_bytes(digest[:8], byteorder="big", signed=False)
    return random.Random(local_seed)


def generate_attitude_deviation(
        seed: Any,
        time_s: float,
        terminal_id: str,
        max_abs_deg: float,
) -> Dict[str, float]:
    """
    输入参数：
    - `seed`: Any
      全局随机种子。
      格式示例：
      `20260623`

    - `time_s`: float
      当前仿真时间，单位为秒。
      格式示例：
      `0.0`
      `15.0`

    - `terminal_id`: str
      飞行终端 ID。
      格式示例：
      `"Flying_Terminal_0"`

    - `max_abs_deg`: float
      姿态角随机偏差最大绝对值，单位为度。
      格式示例：
      `0.0`
      `0.2`

    返回值：
    - `dict`
      pitch / yaw / roll 三个姿态角的偏差，单位为度。
      格式示例：
      {
          "pitch_deg": -0.05,
          "yaw_deg": 0.12,
          "roll_deg": 0.01,
      }

    功能：
    - 为一个飞行终端在一个仿真秒生成一组可复现的姿态随机偏差。
    - 三个姿态角使用同一个局部随机数生成器连续抽样。

    实现思路：
    1. 校验 max_abs_deg 为有限且非负的数值；
    2. 使用 seed、"attitude"、time_s、terminal_id 生成局部随机数生成器；
    3. 分别从 [-max_abs_deg, +max_abs_deg] 中抽取 pitch / yaw / roll 偏差；
    4. max_abs_deg 为 0 时自然返回全 0 偏差。
    """
    # 修改：避免负数、NaN 或无穷大偏差进入姿态更新与天线坐标变换。
    if isinstance(max_abs_deg, bool):
        raise ValueError("max_abs_deg must be a finite non-negative number.")
    try:
        max_abs_deg = float(max_abs_deg)
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError("max_abs_deg must be a finite non-negative number.") from error
    if not math.isfinite(max_abs_deg) or max_abs_deg < 0.0:
        raise ValueError("max_abs_deg must be a finite non-negative number.")

    if max_abs_deg == 0.0:
        return {
            "pitch_deg": 0.0,
            "yaw_deg": 0.0,
            "roll_deg": 0.0,
        }

    time_key = int(time_s)
    rng = make_deterministic_rng(seed, "attitude", time_key, terminal_id)
    return {
        "pitch_deg": rng.uniform(-max_abs_deg, max_abs_deg),
        "yaw_deg": rng.uniform(-max_abs_deg, max_abs_deg),
        "roll_deg": rng.uniform(-max_abs_deg, max_abs_deg),
    }


def generate_tracking_deviation(
        seed: Any,
        time_s: float,
        terminal_id: str,
        beam_id: str,
        max_abs_deg: float,
) -> Tuple[float, float]:
    """
    输入参数：
    - `seed`: Any
      全局随机种子。
      格式示例：
      `20260623`

    - `time_s`: float
      当前仿真时间，单位为秒。
      格式示例：
      `0.0`
      `15.0`

    - `terminal_id`: str
      终端 ID。
      格式示例：
      `"Flying_Terminal_0"`
      `"Fixed_Terminal_0"`

    - `beam_id`: str
      当前进行指向调整的波束 ID。
      格式示例：
      `"LEO_Polar_0_0_TxBeam_0"`

    - `max_abs_deg`: float
      经度 / 纬度随机偏差最大绝对值，单位为度。
      格式示例：
      `0.0`
      `0.01`

    返回值：
    - `tuple[float, float]`
      经度偏差和纬度偏差，单位为度。
      格式示例：
      `(0.003, -0.006)`

    功能：
    - 为一个终端跟踪型波束在一个仿真秒生成一组可复现的跟踪随机偏差。
    - 经度和纬度使用同一个局部随机数生成器连续抽样。

    实现思路：
    1. 校验 max_abs_deg 为有限且非负的数值；
    2. 使用 seed、"tracking"、time_s、terminal_id、beam_id 生成局部随机数生成器；
    3. 分别从 [-max_abs_deg, +max_abs_deg] 中抽取经度和纬度偏差；
    4. max_abs_deg 为 0 时自然返回全 0 偏差。
    """
    # 修改：避免负数、NaN 或无穷大偏差进入随机抽样与后续波束指向计算。
    if isinstance(max_abs_deg, bool):
        raise ValueError("max_abs_deg must be a finite non-negative number.")
    try:
        max_abs_deg = float(max_abs_deg)
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError("max_abs_deg must be a finite non-negative number.") from error
    if not math.isfinite(max_abs_deg) or max_abs_deg < 0.0:
        raise ValueError("max_abs_deg must be a finite non-negative number.")

    if max_abs_deg == 0.0:
        return 0.0, 0.0

    time_key = int(time_s)
    rng = make_deterministic_rng(seed, "tracking", time_key, terminal_id, beam_id)
    longitude_delta_deg = rng.uniform(-max_abs_deg, max_abs_deg)
    latitude_delta_deg = rng.uniform(-max_abs_deg, max_abs_deg)
    return longitude_delta_deg, latitude_delta_deg


def apply_tracking_deviation_to_position(
        position: Dict[str, float],
        longitude_delta_deg: float,
        latitude_delta_deg: float,
) -> Dict[str, float]:
    """
    输入参数：
    - `position`: dict
      原始波束指向位置，使用经纬高格式。
      格式示例：
      {
          "longitude_deg": 116.0,
          "latitude_deg": 39.0,
          "altitude_m": 30000.0,
      }

    - `longitude_delta_deg`: float
      经度偏差，单位为度。
      格式示例：
      `0.003`

    - `latitude_delta_deg`: float
      纬度偏差，单位为度。
      格式示例：
      `-0.006`

    返回值：
    - `dict`
      叠加经纬度偏差后的波束指向位置，高度保持不变。
      格式示例：
      {
          "longitude_deg": 116.003,
          "latitude_deg": 38.994,
          "altitude_m": 30000.0,
      }

    功能：
    - 将跟踪偏差叠加到经纬高位置字典中。

    实现思路：
    1. 复制原始位置字典；
    2. 经度叠加 longitude_delta_deg；
    3. 纬度叠加 latitude_delta_deg；
    4. altitude_m 不做修改。
    """
    return {
        "longitude_deg": float(position["longitude_deg"]) + float(longitude_delta_deg),
        "latitude_deg": float(position["latitude_deg"]) + float(latitude_delta_deg),
        "altitude_m": float(position["altitude_m"]),
    }
