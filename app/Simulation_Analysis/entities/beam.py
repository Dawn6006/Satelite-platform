# -*- coding: utf-8 -*-
"""
Beam 类

根据《系统级卫星通信仿真项目：类设计草案（第一版）》实现的第一版 Beam 类。
当前版本仅实现“当前简单框架下必须实现的属性和方法”，并结合当前项目约定：
1. coverage_center 明确采用经度、纬度、高度（LLH）结构化 dict；
2. Python 版本兼容 3.8。
"""

import copy
from typing import Dict, List, Optional

# from antenna_model import AntennaModel
from Simulation_Analysis.models.antenna_model import AntennaModel

class Beam(object):
    """
    逻辑波束类。

    该类表示卫星侧一个可用于通信服务和资源分配的逻辑波束。
    当前简单版本中，一个 Beam 同时包含上下行基础属性，并维护：
    1. 频率、带宽、功率等基础通信参数；
    2. 波束当前指向信息；
    3. 波束当前覆盖中心；
    4. 波束关联的天线模型；
    5. 当前服务终端列表。
    """

    def __init__(
        self,
        beam_id,
        parent_satellite_id,
        uplink_frequency_hz,
        downlink_frequency_hz,
        uplink_bandwidth_hz,
        downlink_bandwidth_hz,
        max_downlink_tx_power_dbw,
        antenna_model,
        beam_type="service",
        # pointing_direction=None,
        coverage_center=None,
        beamwidth_deg=None,
        served_terminal_ids=None,
        is_active=True,
        max_eirp_dbw=None,
    ):
        """
        初始化波束对象。

        输入参数：
        - beam_id: str
            波束唯一标识。
        - parent_satellite_id: str
            所属卫星 ID。
        - uplink_frequency_hz: float
            上行载波频率，单位 Hz。
        - downlink_frequency_hz: float
            下行载波频率，单位 Hz。
        - uplink_bandwidth_hz: float
            上行带宽，单位 Hz。
        - downlink_bandwidth_hz: float
            下行带宽，单位 Hz。
        - max_downlink_tx_power_dbw: float
            波束下行最大发射功率，单位 dBW。
        - antenna_model: AntennaModel
            波束关联的天线模型对象。
        - beam_type: str
            波束类型。当前版本默认使用 "service"。
        # - pointing_direction: dict 或 None
        #     波束当前指向的结构化字典。
        #     当前支持以下格式：
        #     1. {"type": "fixed_nadir"}
        #     2. {
        #            "type": "geo_point",
        #            "target_llh": {
        #                "longitude_deg": float,
        #                "latitude_deg": float,
        #                "altitude_m": float,
        #            }
        #        }
        #     3. {
        #            "type": "target_tracking",
        #            "target_id": str
        #        }
        #     若为 None，则使用默认值 {"type": "fixed_nadir"}。
        - coverage_center: dict 或 None
            波束当前覆盖中心，采用 LLH 结构化字典：
            {
                "coordinate_type": "llh",
                "longitude_deg": float,
                "latitude_deg": float,
                "altitude_m": float,
            }
            若为 None，则默认使用原点经纬高。
        - beamwidth_deg: float 或 None
            波束宽度，单位为度。
            若为 None，则默认取 antenna_model.get_beamwidth_deg() 的返回值。
        - served_terminal_ids: list 或 None
            当前服务终端 ID 列表。若为 None，则初始化为空列表。
        - is_active: bool
            波束是否启用。
        - max_eirp_dbw: float 或 None
            波束最大 EIRP，单位 dBW。
            格式示例：46.02

        输出：
        - 无返回值。

        功能说明：
        - 保存当前简单框架所需的基础属性；
        - 校验波束输入参数合法性；
        - 统一当前项目中波束指向与覆盖中心的数据格式。
        """
        if not isinstance(beam_id, str) or not beam_id:
            raise ValueError("beam_id 必须是非空字符串。")

        if not isinstance(parent_satellite_id, str) or not parent_satellite_id:
            raise ValueError("parent_satellite_id 必须是非空字符串。")

        if not isinstance(beam_type, str) or not beam_type:
            raise ValueError("beam_type 必须是非空字符串。")

        if not isinstance(antenna_model, AntennaModel):
            raise ValueError("antenna_model 必须是 AntennaModel 类型对象。")

        self._validate_positive_number(uplink_frequency_hz, "uplink_frequency_hz")
        self._validate_positive_number(downlink_frequency_hz, "downlink_frequency_hz")
        self._validate_positive_number(uplink_bandwidth_hz, "uplink_bandwidth_hz")
        self._validate_positive_number(downlink_bandwidth_hz, "downlink_bandwidth_hz")
        self._validate_number(max_downlink_tx_power_dbw, "max_downlink_tx_power_dbw")

        if max_eirp_dbw is not None:
            self._validate_number(max_eirp_dbw, "max_eirp_dbw")

        # if pointing_direction is None:
        #     pointing_direction = {"type": "fixed_nadir"}
        # normalized_pointing_direction = self._normalize_pointing_direction(
        #     pointing_direction
        # )

        if coverage_center is None:
            coverage_center = {
                "coordinate_type": "llh",
                "longitude_deg": 0.0,
                "latitude_deg": 0.0,
                "altitude_m": 0.0,
            }
        normalized_coverage_center = self._normalize_coverage_center(
            coverage_center
        )

        if beamwidth_deg is None:
            beamwidth_deg = antenna_model.get_beamwidth_deg()
        self._validate_positive_number(beamwidth_deg, "beamwidth_deg")

        normalized_served_terminal_ids = self._normalize_served_terminal_ids(
            served_terminal_ids
        )

        if not isinstance(is_active, bool):
            raise ValueError("is_active 必须是 bool 类型。")

        # ====================
        # 当前简单框架下必须实现的属性
        # ====================

        # 波束唯一标识
        self.beam_id = beam_id

        # 所属卫星 ID
        self.parent_satellite_id = parent_satellite_id

        # 波束类型，当前简单版本可统一为 service
        self.beam_type = beam_type

        # 上行载波频率，单位 Hz
        self.uplink_frequency_hz = float(uplink_frequency_hz)

        # 下行载波频率，单位 Hz
        self.downlink_frequency_hz = float(downlink_frequency_hz)

        # 上行带宽，单位 Hz
        self.uplink_bandwidth_hz = float(uplink_bandwidth_hz)

        # 下行带宽，单位 Hz
        self.downlink_bandwidth_hz = float(downlink_bandwidth_hz)

        # 波束下行最大发射功率，单位 dBW
        self.max_downlink_tx_power_dbw = float(max_downlink_tx_power_dbw)

        # 波束最大 EIRP，单位 dBW
        self.max_eirp_dbw = None if max_eirp_dbw is None else float(max_eirp_dbw)

        # 当前波束指向，采用结构化字典描述
        # self.pointing_direction = normalized_pointing_direction

        # 当前覆盖中心，采用 LLH 结构化字典描述
        self.coverage_center = normalized_coverage_center

        # 波束宽度，单位为度
        self.beamwidth_deg = float(beamwidth_deg)

        # 波束关联的天线模型对象
        self.antenna_model = antenna_model

        # 当前服务终端 ID 列表
        self.served_terminal_ids = normalized_served_terminal_ids

        # 波束是否启用
        self.is_active = is_active

    def _validate_number(self, value, field_name):
        """
        校验输入值是否为可转为浮点数的数值。

        输入参数：
        - value: 任意对象
            待校验的输入值。
        - field_name: str
            字段名称，用于构造错误提示信息。

        输出：
        - 无返回值。

        功能说明：
        - 用于检查频率、带宽、功率等数值型字段的基础合法性；
        - 若输入值无法转换为浮点数，则抛出异常。
        """
        try:
            float(value)
        except (TypeError, ValueError):
            raise ValueError("{} 必须为数值。".format(field_name))

    def _validate_positive_number(self, value, field_name):
        """
        校验输入值是否为正数。

        输入参数：
        - value: 任意对象
            待校验的输入值。
        - field_name: str
            字段名称，用于构造错误提示信息。

        输出：
        - 无返回值。

        功能说明：
        - 用于检查频率、带宽、波束宽度等必须为正的字段；
        - 若输入值不是正数，则抛出异常。
        """
        self._validate_number(value, field_name)
        if float(value) <= 0.0:
            raise ValueError("{} 必须为正数。".format(field_name))

    def _normalize_pointing_direction(self, pointing_direction):
        """
        校验并规范化波束指向字典。

        输入参数：
        - pointing_direction: dict
            原始波束指向字典。

        输出：
        - dict
            校验通过后的标准化指向字典。

        功能说明：
        - 统一当前版本 Beam 的波束指向表示格式；
        - 支持 fixed_nadir、geo_point、target_tracking 三种结构；
        - 为后续扩展动态指向与目标跟踪保留兼容接口。
        """
        if not isinstance(pointing_direction, dict):
            raise ValueError("pointing_direction 必须为 dict。")

        direction_type = pointing_direction.get("type")
        if not isinstance(direction_type, str) or not direction_type:
            raise ValueError("pointing_direction['type'] 必须是非空字符串。")

        if direction_type == "fixed_nadir":
            return {"type": "fixed_nadir"}

        if direction_type == "geo_point":
            if "target_llh" not in pointing_direction:
                raise ValueError(
                    "当 pointing_direction['type'] 为 'geo_point' 时，必须包含 target_llh。"
                )
            normalized_target_llh = self._normalize_llh_position(
                pointing_direction["target_llh"],
                allow_coordinate_type=False,
            )
            return {
                "type": "geo_point",
                "target_llh": normalized_target_llh,
            }

        if direction_type == "target_tracking":
            target_id = pointing_direction.get("target_id")
            if not isinstance(target_id, str) or not target_id:
                raise ValueError(
                    "当 pointing_direction['type'] 为 'target_tracking' 时，"
                    "target_id 必须是非空字符串。"
                )
            return {
                "type": "target_tracking",
                "target_id": target_id,
            }

        raise ValueError(
            "当前版本不支持的 pointing_direction 类型：{}。".format(direction_type)
        )

    def _normalize_llh_position(self, position_dict, allow_coordinate_type=True):
        """
        校验并规范化经度、纬度、高度位置字典。

        输入参数：
        - position_dict: dict
            原始位置字典。
        - allow_coordinate_type: bool
            是否允许并校验 coordinate_type 字段。
            当该值为 True 时，要求 coordinate_type 为 "llh"；
            当该值为 False 时，不要求用户提供该字段。

        输出：
        - dict
            标准化后的 LLH 位置字典。

        功能说明：
        - 统一 Beam 类中所有经纬高位置字段的数据格式；
        - 校验经度、纬度、高度字段的存在性与数值合法性；
        - 约束纬度范围在 [-90, 90]，经度范围在 [-180, 180]。
        """
        if not isinstance(position_dict, dict):
            raise ValueError("位置字段必须为 dict。")

        if allow_coordinate_type:
            coordinate_type = position_dict.get("coordinate_type")
            if coordinate_type != "llh":
                raise ValueError("位置字段的 coordinate_type 必须为 'llh'。")

        required_keys = ["longitude_deg", "latitude_deg", "altitude_m"]
        for key in required_keys:
            if key not in position_dict:
                raise ValueError("位置字段缺少必要键：{}。".format(key))
            self._validate_number(position_dict[key], key)

        longitude_deg = float(position_dict["longitude_deg"])
        latitude_deg = float(position_dict["latitude_deg"])
        altitude_m = float(position_dict["altitude_m"])

        if longitude_deg < -180.0 or longitude_deg > 180.0:
            raise ValueError("longitude_deg 必须位于 [-180, 180] 范围内。")

        if latitude_deg < -90.0 or latitude_deg > 90.0:
            raise ValueError("latitude_deg 必须位于 [-90, 90] 范围内。")

        return {
            "coordinate_type": "llh",
            "longitude_deg": longitude_deg,
            "latitude_deg": latitude_deg,
            "altitude_m": altitude_m,
        }

    def _normalize_coverage_center(self, coverage_center):
        """
        校验并规范化波束覆盖中心。

        输入参数：
        - coverage_center: dict
            原始覆盖中心字典。

        输出：
        - dict
            标准化后的覆盖中心字典。

        功能说明：
        - 将 coverage_center 统一为 LLH 结构化字典；
        - 便于后续几何计算、日志输出与接口扩展。
        """
        return self._normalize_llh_position(
            coverage_center,
            allow_coordinate_type=True,
        )

    def _normalize_served_terminal_ids(self, served_terminal_ids):
        """
        校验并规范化服务终端 ID 列表。

        输入参数：
        - served_terminal_ids: list 或 None
            原始终端 ID 列表。

        输出：
        - list
            去重并保持原有顺序后的终端 ID 列表。

        功能说明：
        - 统一 Beam 对服务终端列表的存储形式；
        - 避免重复终端 ID 被初始化到列表中。
        """
        if served_terminal_ids is None:
            return []

        if not isinstance(served_terminal_ids, list):
            raise ValueError("served_terminal_ids 必须为 list 或 None。")

        normalized_ids = []
        seen_ids = set()
        for terminal_id in served_terminal_ids:
            if not isinstance(terminal_id, str) or not terminal_id:
                raise ValueError("served_terminal_ids 中的元素必须是非空字符串。")
            if terminal_id not in seen_ids:
                normalized_ids.append(terminal_id)
                seen_ids.add(terminal_id)

        return normalized_ids

    def get_uplink_frequency_hz(self):
        """
        返回上行频率。

        输入参数：
        - 无。

        输出：
        - float
            波束当前上行载波频率，单位 Hz。

        功能说明：
        - 为链路预算、接入选择与资源管理模块提供统一的上行频率读取接口。
        """
        return self.uplink_frequency_hz

    def get_downlink_frequency_hz(self):
        """
        返回下行频率。

        输入参数：
        - 无。

        输出：
        - float
            波束当前下行载波频率，单位 Hz。

        功能说明：
        - 为链路预算、干扰分析与下行信号计算提供统一的下行频率读取接口。
        """
        return self.downlink_frequency_hz

    def get_uplink_bandwidth_hz(self):
        """
        返回上行带宽。

        输入参数：
        - 无。

        输出：
        - float
            波束当前上行带宽，单位 Hz。

        功能说明：
        - 为上行业务配置与资源检查提供统一带宽读取接口。
        """
        return self.uplink_bandwidth_hz

    def get_downlink_bandwidth_hz(self):
        """
        返回下行带宽。

        输入参数：
        - 无。

        输出：
        - float
            波束当前下行带宽，单位 Hz。

        功能说明：
        - 为下行业务配置与资源检查提供统一带宽读取接口。
        """
        return self.downlink_bandwidth_hz

    def get_max_downlink_tx_power_dbw(self):
        """
        返回波束下行发射功率。

        输入参数：
        - 无。

        输出：
        - float
            波束当前配置的下行最大发射功率，单位 dBW。

        功能说明：
        - 为下行链路预算和功率配置提供统一读取接口。
        """
        return self.max_downlink_tx_power_dbw

    def get_max_eirp_dbw(self):
        """
        返回波束最大 EIRP。

        输入参数：
        - 无。

        输出：
        - float 或 None
            波束主瓣峰值方向的最大 EIRP，单位 dBW。
            格式示例：46.02

        功能说明：
        - 为 EIRP + G/T 口径下的下行链路预算提供波束级最大 EIRP 配置。

        实现思路：
        - 直接返回初始化阶段保存的 max_eirp_dbw；当旧配置未提供该字段时返回 None。
        """
        return self.max_eirp_dbw

    # def get_pointing_direction(self):
    #     """
    #     返回波束当前指向。
    #
    #     输入参数：
    #     - 无。
    #
    #     输出：
    #     - dict
    #         波束当前指向的结构化字典副本。
    #
    #     功能说明：
    #     - 提供统一的波束指向读取接口；
    #     - 返回副本以避免外部代码直接修改内部状态。
    #     """
    #     return copy.deepcopy(self.pointing_direction)

    def get_coverage_center(self):
        """
        返回波束当前覆盖中心。

        输入参数：
        - 无。

        输出：
        - coverage_center: dict 或 None
            波束当前覆盖中心，采用 LLH 结构化字典：
            {
                "coordinate_type": "llh",
                "longitude_deg": float,
                "latitude_deg": float,
                "altitude_m": float,
            }

        功能说明：
        - 提供统一的波束指向读取接口；
        - 返回副本以避免外部代码直接修改内部状态。
        """
        return copy.deepcopy(self.coverage_center)

    def get_antenna_model(self):
        """
        返回关联天线模型。

        输入参数：
        - 无。

        输出：
        - AntennaModel
            波束关联的天线模型对象。

        功能说明：
        - 供链路计算、波束增益查询与参数读取模块使用。
        """
        return self.antenna_model


    def set_coverage_center(self, coverage_center):
        """
        Update the beam coverage center with a validated LLH position.
        """
        self.coverage_center = copy.deepcopy(
            self._normalize_coverage_center(coverage_center)
        )



    def add_served_terminal(self, terminal_id):
        """
        将终端加入服务列表。

        输入参数：
        - terminal_id: str
            待加入的终端 ID。

        输出：
        - 无返回值。

        功能说明：
        - 将一个终端 ID 加入当前波束的服务终端列表；
        - 若该终端已存在，则不重复加入。
        """
        if not isinstance(terminal_id, str) or not terminal_id:
            raise ValueError("terminal_id 必须是非空字符串。")

        if terminal_id not in self.served_terminal_ids:
            self.served_terminal_ids.append(terminal_id)

    def remove_served_terminal(self, terminal_id):
        """
        将终端从服务列表移除。

        输入参数：
        - terminal_id: str
            待移除的终端 ID。

        输出：
        - 无返回值。

        功能说明：
        - 将一个终端 ID 从当前波束的服务终端列表中移除；
        - 若该终端当前不在列表中，则保持原状态不变。
        """
        if not isinstance(terminal_id, str) or not terminal_id:
            raise ValueError("terminal_id 必须是非空字符串。")

        if terminal_id in self.served_terminal_ids:
            self.served_terminal_ids.remove(terminal_id)
