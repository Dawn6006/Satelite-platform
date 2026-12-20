# -*- coding: utf-8 -*-
"""
transmit_beam.py
================

卫星发射波束实体。

当前阶段只定义对象结构和基础访问接口，尚不接入卫星对象、配置构造、
波束分配或下行 SNR 主流程。
"""

from __future__ import annotations

from copy import deepcopy
import math
from typing import Any, Dict, List, Optional


class TransmitBeam(object):
    """
    卫星发射波束。

    该类表示卫星侧用于下行发射的波束资源。beam_type 仅表示用途，
    当前约定为 "service" 或 "signaling"，不表示发射/接收方向。
    """

    def __init__(
        self,
        beam_id: str,
        parent_satellite_id: str,
        downlink_frequency_hz: float,
        downlink_bandwidth_hz: float,
        max_downlink_tx_power_dbw: float,
        max_eirp_dbw: Optional[float],
        tx_antenna_model: Any,
        beam_type: str = "service",
        pointing_direction: Optional[Dict[str, Any]] = None,
        coverage_center: Optional[Dict[str, Any]] = None,
        beamwidth_deg: Optional[float] = None,
        served_terminal_ids: Optional[List[str]] = None,
        is_active: bool = True,
        beam_pointing_strategy: Optional[str] = None,
    ) -> None:
        """
        输入参数：
            beam_id: str
                发射波束 ID。示例："LEO_Polar_0_0_TxBeam_0"。
            parent_satellite_id: str
                所属卫星 ID。示例："LEO_Polar_0_0"。
            downlink_frequency_hz: float
                下行载波频率，单位 Hz。示例：19e9。
            downlink_bandwidth_hz: float
                下行带宽，单位 Hz。示例：100e6。
            max_downlink_tx_power_dbw: float
                下行最大发射功率，单位 dBW。示例：20.0。
            max_eirp_dbw: float or None
                主瓣峰值方向最大 EIRP，单位 dBW。示例：46.02。
            tx_antenna_model: Any
                发射侧天线模型对象。示例：AntennaModel(...)。
            beam_type: str
                波束用途。示例："service" 或 "signaling"。
            pointing_direction: dict or None
                波束指向描述。示例：{"type": "fixed_nadir"}。
            coverage_center: dict or None
                覆盖中心 LLH 字典。示例：
                {"coordinate_type": "llh", "longitude_deg": 105.0,
                 "latitude_deg": 30.0, "altitude_m": 0.0}。
            beamwidth_deg: float or None
                波束宽度，单位度。示例：2.0。
            served_terminal_ids: list[str] or None
                当前服务终端 ID 列表。示例：["Flying_Terminal_0"]。
            is_active: bool
                当前波束是否可分配。示例：True。
            beam_pointing_strategy: str or None
                波束覆盖中心调整策略。示例："fixed_subsatellite"、"terminal_tracking" 或 None。

        返回值：
            None

        功能和思路：
            保存发射波束的下行链路参数、发射天线模型、覆盖中心和
            一波束服务一终端场景下的资源占用状态。当前实现只做必要的
            赋值和浅层默认值处理，覆盖中心写入前执行 LLH 格式与范围校验。
            remaining_allocatable_bandwidth_hz 不作为外部构造参数传入，
            初始化时直接由 uplink_bandwidth_hz 派生，用于记录当前仿真步内仍可分配的带宽。
            beam_pointing_strategy 仅记录策略名称，具体覆盖中心调整由上层调度逻辑执行。
        """
        self.beam_id = beam_id
        self.parent_satellite_id = parent_satellite_id
        self.beam_type = beam_type
        self.beam_pointing_strategy = beam_pointing_strategy
        self.downlink_frequency_hz = float(downlink_frequency_hz)
        self.downlink_bandwidth_hz = float(downlink_bandwidth_hz)
        self.remaining_allocatable_bandwidth_hz = self.downlink_bandwidth_hz
        self.max_downlink_tx_power_dbw = float(max_downlink_tx_power_dbw)
        self.max_eirp_dbw = None if max_eirp_dbw is None else float(max_eirp_dbw)
        self.tx_antenna_model = tx_antenna_model
        self.pointing_direction = deepcopy(pointing_direction or {"type": "fixed_nadir"})
        coverage_center = coverage_center or {
            "coordinate_type": "llh",
            "longitude_deg": 0.0,
            "latitude_deg": 0.0,
            "altitude_m": 0.0,
        }
        # 修改：构造阶段与运行时更新共用同一 LLH 写入校验。
        self._validate_coverage_center_llh(coverage_center)
        self.coverage_center = deepcopy(coverage_center)
        self.beamwidth_deg = None if beamwidth_deg is None else float(beamwidth_deg)
        self.served_terminal_ids = list(served_terminal_ids or [])
        self.is_active = bool(is_active)

    # 修改：为发射波束新增独立的覆盖中心 LLH 校验入口。
    @staticmethod
    def _validate_coverage_center_llh(coverage_center: Dict[str, Any]) -> None:
        """
        输入参数：
            coverage_center: dict
                待写入的 LLH 覆盖中心字典。示例：
                {"coordinate_type": "llh", "longitude_deg": 116.0,
                 "latitude_deg": 39.0, "altitude_m": 10000.0}。

        返回值：
            None
                校验通过时不返回值；校验失败时抛出 ValueError。
                格式示例：None。

        功能和思路：
            校验发射波束覆盖中心是否为可用于后续几何计算的 LLH 位置。
            依次检查字典结构、坐标类型、经纬高的有限数值属性及经纬度范围，
            防止非法坐标写入 TransmitBeam。
        """
        if not isinstance(coverage_center, dict):
            raise ValueError("coverage_center must be an LLH dictionary.")

        required_keys = (
            "coordinate_type",
            "longitude_deg",
            "latitude_deg",
            "altitude_m",
        )
        if any(key not in coverage_center for key in required_keys):
            raise ValueError("coverage_center is missing required LLH fields.")
        if coverage_center["coordinate_type"] != "llh":
            raise ValueError("coverage_center coordinate_type must be 'llh'.")

        longitude_deg = coverage_center["longitude_deg"]
        latitude_deg = coverage_center["latitude_deg"]
        altitude_m = coverage_center["altitude_m"]
        values = (longitude_deg, latitude_deg, altitude_m)
        if any(
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            for value in values
        ):
            raise ValueError("coverage_center longitude, latitude and altitude must be finite numbers.")
        try:
            longitude_value, latitude_value, altitude_value = (
                float(value) for value in values
            )
        except OverflowError as error:
            raise ValueError(
                "coverage_center longitude, latitude and altitude must be finite numbers."
            ) from error
        if not all(math.isfinite(value) for value in (longitude_value, latitude_value, altitude_value)):
            raise ValueError("coverage_center longitude, latitude and altitude must be finite numbers.")
        if not -180.0 <= longitude_value <= 180.0:
            raise ValueError("coverage_center longitude_deg must be within [-180, 180].")
        if not -90.0 <= latitude_value <= 90.0:
            raise ValueError("coverage_center latitude_deg must be within [-90, 90].")

    def get_downlink_frequency_hz(self) -> float:
        """
        输入参数：
            无。

        返回值：
            float
                下行载波频率，单位 Hz。示例：19000000000.0。

        功能和思路：
            为下行链路预算读取发射波束的载波频率。
        """
        return self.downlink_frequency_hz

    def get_downlink_bandwidth_hz(self) -> float:
        """
        输入参数：
            无。

        返回值：
            float
                下行带宽，单位 Hz。示例：100000000.0。

        功能和思路：
            为下行链路预算读取发射波束的带宽。
        """
        return self.downlink_bandwidth_hz

    def get_max_downlink_tx_power_dbw(self) -> float:
        """
        输入参数：
            无。

        返回值：
            float
                下行最大发射功率，单位 dBW。示例：20.0。

        功能和思路：
            为传统功率口径的下行链路预算读取发射功率。
        """
        return self.max_downlink_tx_power_dbw

    def get_remaining_allocatable_bandwidth_hz(self) -> float:
        """
        返回当前剩余可分配带宽。

        输入参数：
            无。

        返回值：
            float
                当前剩余可分配带宽，单位 Hz。格式示例：100000000.0。

        功能和实现思路：
            直接返回对象中保存的 remaining_allocatable_bandwidth_hz，
            供后续带宽分配逻辑判断波束资源是否充足。
        """
        return self.remaining_allocatable_bandwidth_hz

    def deduct_allocatable_bandwidth_hz(self, bandwidth_hz: float) -> bool:
        """
        尝试扣减当前剩余可分配带宽。

        输入参数：
            bandwidth_hz: float
                本次扣减的带宽，单位 Hz。格式示例：125000.0。

        返回值：
            bool
                扣减是否成功。格式示例：True 或 False。

        功能和实现思路：
            将输入转为 float 后检查剩余可分配带宽是否足够；
            足够时扣减并返回 True，不足时不修改剩余带宽并返回 False。
        """
        bandwidth_hz = float(bandwidth_hz)
        # if bandwidth_hz < 0.0:
        #     raise ValueError("bandwidth_hz cannot be negative.")
        if bandwidth_hz > self.remaining_allocatable_bandwidth_hz:
            return False
        self.remaining_allocatable_bandwidth_hz -= bandwidth_hz
        return True

    def reset_remaining_allocatable_bandwidth(self) -> None:
        """
        重置当前剩余可分配带宽。

        输入参数：
            无。

        返回值：
            None

        功能和实现思路：
            将 remaining_allocatable_bandwidth_hz 恢复为对象初始化阶段保存的
            downlink_bandwidth_hz，供每个仿真步重新开始带宽分配时调用。
        """
        self.remaining_allocatable_bandwidth_hz = self.downlink_bandwidth_hz

    def get_max_eirp_dbw(self) -> Optional[float]:
        """
        输入参数：
            无。

        返回值：
            float or None
                主瓣峰值方向最大 EIRP，单位 dBW。示例：46.02。

        功能和思路：
            为 EIRP + G/T 口径的下行链路预算读取发射波束最大 EIRP。
        """
        return self.max_eirp_dbw

    def get_pointing_direction(self) -> Dict[str, Any]:
        """
        输入参数：
            无。

        返回值：
            dict
                波束指向描述。示例：{"type": "fixed_nadir"}。

        功能和思路：
            返回发射波束当前指向，供后续覆盖、指向或调试逻辑使用。
        """
        return deepcopy(self.pointing_direction)

    def get_beam_pointing_strategy(self) -> Optional[str]:
        """
        输入参数：
            无。

        返回值：
            Optional[str]
                波束覆盖中心调整策略。示例："fixed_subsatellite"、"terminal_tracking" 或 None。

        功能和思路：
            返回初始化阶段保存的 beam_pointing_strategy 字段，供上层指向调整逻辑
            判断当前波束应采用固定星下点还是跟踪终端等策略。
        """
        return self.beam_pointing_strategy

    def get_coverage_center(self) -> Dict[str, Any]:
        """
        输入参数：
            无。

        返回值：
            dict
                覆盖中心 LLH 字典。示例：
                {"coordinate_type": "llh", "longitude_deg": 105.0,
                 "latitude_deg": 30.0, "altitude_m": 0.0}。

        功能和思路：
            返回发射波束当前覆盖中心。当前项目仍采用一波束服务一终端，
            覆盖中心后续会跟踪终端当前位置。
        """
        return deepcopy(self.coverage_center)

    def set_coverage_center(self, coverage_center: Dict[str, Any]) -> None:
        """
        输入参数：
            coverage_center: dict
                新覆盖中心 LLH 字典。示例：
                {"coordinate_type": "llh", "longitude_deg": 116.0,
                 "latitude_deg": 39.0, "altitude_m": 10000.0}。

        返回值：
            None

        功能和思路：
            校验后更新发射波束覆盖中心，用于保持一波束服务一终端的现有语义。
        """
        # 修改：所有运行时覆盖中心写入前执行本类 LLH 校验。
        self._validate_coverage_center_llh(coverage_center)
        self.coverage_center = deepcopy(coverage_center)

    def get_tx_antenna_model(self) -> Any:
        """
        输入参数：
            无。

        返回值：
            Any
                发射侧天线模型对象。示例：AntennaModel(...)。

        功能和思路：
            返回发射波束使用的发射天线模型。
        """
        return self.tx_antenna_model

    # def get_antenna_model(self) -> Any:
    #     """
    #     输入参数：
    #         无。
    #
    #     返回值：
    #         Any
    #             发射侧天线模型对象。示例：AntennaModel(...)。
    #
    #     功能和思路：
    #         保留与现有链路预算模块一致的读取接口；对 TransmitBeam 而言，
    #         antenna_model 等价于 tx_antenna_model。
    #     """
    #     return self.tx_antenna_model

    def add_served_terminal(self, terminal_id: str) -> None:
        """
        输入参数：
            terminal_id: str
                终端 ID。示例："Fixed_Terminal_0"。

        返回值：
            None

        功能和思路：
            将终端加入发射波束服务列表；若已存在则不重复加入。
        """

        if not isinstance(terminal_id, str) or not terminal_id:
            raise ValueError("terminal_id 必须是非空字符串。")

        if terminal_id not in self.served_terminal_ids:
            self.served_terminal_ids.append(terminal_id)

    def remove_served_terminal(self, terminal_id: str) -> None:
        """
        输入参数：
            terminal_id: str
                终端 ID。示例："Fixed_Terminal_0"。

        返回值：
            None

        功能和思路：
            将终端从发射波束服务列表移除；若不存在则保持原状态。
        """
        if terminal_id in self.served_terminal_ids:
            self.served_terminal_ids.remove(terminal_id)

    def __repr__(self) -> str:
        """
        输入参数：
            无。

        返回值：
            str
                对象摘要。示例："TransmitBeam(beam_id='...', beam_type='service')"。

        功能和思路：
            生成简短可读的调试字符串。
        """
        return (
            "TransmitBeam(beam_id={!r}, parent_satellite_id={!r}, "
            "beam_type={!r}, is_active={!r})"
        ).format(
            self.beam_id,
            self.parent_satellite_id,
            self.beam_type,
            self.is_active,
        )


__all__ = ["TransmitBeam"]
