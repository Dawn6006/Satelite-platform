# -*- coding: utf-8 -*-
"""
TTCStation 测控站实体类。

本类只负责定义测控站对象本身，不负责把测控站加入场景、仿真主循环或 UI。

设计约定：
1. 测控站对象 ID 使用 ``TTC_Station_{i}``，其中 i 从 0 开始；
2. 测控站连接卫星所需的属性和方法继承自 FixedTerminal；
3. 测控站作为独立节点类型保存 station_id 和 station_type；
4. 测控站通过不经过卫星的直接地空链路连接飞行终端；
5. 测控站到飞行终端的配置与运行状态由本类单独维护；
6. 测控站位置文件使用独立的 Output_Files/Position/TTC_Station 目录。

Python 版本兼容 3.8。
"""

import copy
import csv
from pathlib import Path
from typing import Any, Dict, List, Optional

from Simulation_Analysis.entities.fixed_terminal import FixedTerminal


class TTCStation(FixedTerminal):
    """独立的测控站实体类。"""

    ID_PREFIX = "TTC_Station_"
    STATION_TYPE = "ttc_station"
    AIR_LINK_MODE = "direct"
    POSITION_OUTPUT_DIR_NAME = "TTC_Station"

    def __init__(
        self,
        station_id: str,
        position: Dict[str, Any],
        antenna_set_list: List[Dict[str, Any]],
        tracked_flying_terminal_ids: Optional[List[str]] = None,
        fly_served_terminal_ids: Optional[List[str]] = None,
        air_link_antenna_set_list: Optional[List[Dict[str, Any]]] = None,
        air_link_config: Optional[Dict[str, Any]] = None,
        **fixed_terminal_kwargs: Any
    ) -> None:
        """
        初始化测控站。

        参数：
            station_id:
                测控站唯一 ID，例如 ``TTC_Station_0``。
            position:
                测控站 LLH 位置字典，结构与 FixedTerminal.position 一致。
            antenna_set_list:
                测控站连接卫星时使用的发射/接收天线套装列表。
            tracked_flying_terminal_ids:
                允许该测控站测控的飞行终端 ID 列表。
            fly_served_terminal_ids:
                当前由该测控站服务的飞行终端 ID 列表；默认初始化为空列表。
            air_link_antenna_set_list:
                测控站与飞行终端直接通信时使用的天线套装列表。
            air_link_config:
                测控站与飞行终端直接链路的静态配置。
            fixed_terminal_kwargs:
                透传给 FixedTerminal 的卫星链路初始化参数，例如 attitude、
                tx_power_dbw、max_eirp_dbw、noise_temperature_k、
                max_g_over_t_db_per_k 和 bandwidth_demand_map。
        """
        normalized_station_id = self._normalize_station_id(station_id)
        normalized_tracked_ids = self._normalize_flying_terminal_ids(
            tracked_flying_terminal_ids,
            "tracked_flying_terminal_ids",
        )
        normalized_fly_served_ids = self._normalize_fly_served_terminal_ids(
            fly_served_terminal_ids
        )
        normalized_air_link_antennas = self._normalize_air_link_antenna_set_list(
            air_link_antenna_set_list
        )
        normalized_air_link_config = self._normalize_air_link_config(air_link_config)

        if "terminal_id" in fixed_terminal_kwargs:
            raise TypeError(
                "TTCStation 使用 station_id 生成 terminal_id，"
                "请不要在 fixed_terminal_kwargs 中重复传入 terminal_id。"
            )

        # 卫星链路部分完全复用 FixedTerminal 的属性、校验和公共接口。
        super().__init__(
            terminal_id=normalized_station_id,
            position=position,
            antenna_set_list=antenna_set_list,
            **fixed_terminal_kwargs
        )

        # 测控站独立身份。terminal_id 由父类保存，用于兼容现有终端算法。
        self.station_id = normalized_station_id
        self.ttc_station_id = self.terminal_id
        self.station_type = self.STATION_TYPE

        # 测控站与飞行终端采用直接地空链路，不通过卫星中转。
        self.air_link_mode = self.AIR_LINK_MODE

        # 测控站允许测控的飞行终端集合。
        self.tracked_flying_terminal_ids = normalized_tracked_ids

        # 当前由该测控站服务的飞行终端 ID 列表，是接入切换关系的唯一数据源。
        self.fly_served_terminal_ids = normalized_fly_served_ids

        # 测控站与飞行终端直接链路使用的独立天线和静态配置。
        self.air_link_antenna_set_list = normalized_air_link_antennas
        self.air_link_config = normalized_air_link_config

        # key 为 Flying_Terminal ID，value 为该终端当前链路状态字典。
        self.air_link_state_map = {}  # type: Dict[str, Dict[str, Any]]

    @classmethod
    def _normalize_station_id(cls, station_id: Any) -> str:
        """校验并返回 ``TTC_Station_{i}`` 格式的测控站 ID，i 从 0 开始。"""
        if not isinstance(station_id, str) or not station_id:
            raise ValueError("station_id 必须是非空字符串。")
        if not station_id.startswith(cls.ID_PREFIX):
            raise ValueError(
                "station_id 必须使用 TTC_Station_{i} 格式，例如 TTC_Station_0。"
            )

        index_text = station_id[len(cls.ID_PREFIX):]
        if not index_text.isdigit() or int(index_text) < 0:
            raise ValueError("TTC_Station_{i} 中的 i 必须是从 0 开始的非负整数。")
        return station_id

    @staticmethod
    def _normalize_flying_terminal_ids(
        terminal_ids: Optional[List[str]],
        field_name: str,
    ) -> List[str]:
        """校验飞行终端 ID 列表，保持原顺序并去除重复项。"""
        if terminal_ids is None:
            return []
        if not isinstance(terminal_ids, (list, tuple)):
            raise ValueError("{} 必须是 list、tuple 或 None。".format(field_name))

        normalized_ids = []  # type: List[str]
        for terminal_id in terminal_ids:
            if not isinstance(terminal_id, str) or not terminal_id:
                raise ValueError("{} 中的每个 ID 都必须是非空字符串。".format(field_name))
            if terminal_id not in normalized_ids:
                normalized_ids.append(terminal_id)
        return normalized_ids

    @classmethod
    def _normalize_fly_served_terminal_ids(
        cls,
        fly_served_terminal_ids: Optional[List[str]],
    ) -> List[str]:
        """校验飞行终端服务列表，去除重复 ID 并保持原顺序。"""
        return cls._normalize_flying_terminal_ids(
            fly_served_terminal_ids,
            "fly_served_terminal_ids",
        )

    @staticmethod
    def _normalize_air_link_antenna_set_list(
        antenna_set_list: Optional[List[Dict[str, Any]]]
    ) -> List[Dict[str, Any]]:
        """校验测控地空链路天线套装列表。"""
        if antenna_set_list is None:
            return []
        if not isinstance(antenna_set_list, (list, tuple)):
            raise ValueError("air_link_antenna_set_list 必须是 list、tuple 或 None。")

        normalized_list = []  # type: List[Dict[str, Any]]
        for antenna_set in antenna_set_list:
            if not isinstance(antenna_set, dict):
                raise ValueError("air_link_antenna_set_list 中的每一项都必须是 dict。")
            normalized_list.append(dict(antenna_set))
        return normalized_list

    @staticmethod
    def _normalize_air_link_config(
        air_link_config: Optional[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """校验并复制测控地空链路静态配置。"""
        if air_link_config is None:
            return {}
        if not isinstance(air_link_config, dict):
            raise ValueError("air_link_config 必须是 dict 或 None。")
        return copy.deepcopy(air_link_config)

    def get_station_id(self) -> str:
        """返回测控站 ID。"""
        return self.station_id

    def get_station_type(self) -> str:
        """返回测控站节点类型。"""
        return self.station_type

    def get_tracked_flying_terminal_ids(self) -> List[str]:
        """返回允许测控的飞行终端 ID 列表副本。"""
        return list(self.tracked_flying_terminal_ids)

    def set_tracked_flying_terminal_ids(self, terminal_ids: List[str]) -> None:
        """更新允许测控的飞行终端 ID 列表。"""
        self.tracked_flying_terminal_ids = self._normalize_flying_terminal_ids(
            terminal_ids,
            "tracked_flying_terminal_ids",
        )

        allowed_ids = set(self.tracked_flying_terminal_ids)
        self.connected_flying_terminal_ids = [
            terminal_id
            for terminal_id in self.connected_flying_terminal_ids
            if terminal_id in allowed_ids
        ]
        self.air_link_state_map = {
            terminal_id: state
            for terminal_id, state in self.air_link_state_map.items()
            if terminal_id in allowed_ids
        }

    @property
    def connected_flying_terminal_ids(self) -> List[str]:
        """兼容旧名称；实际数据统一保存在 fly_served_terminal_ids 中。"""
        return self.fly_served_terminal_ids

    @connected_flying_terminal_ids.setter
    def connected_flying_terminal_ids(self, terminal_ids: List[str]) -> None:
        """兼容旧名称的写入，并统一执行服务终端 ID 校验。"""
        self.fly_served_terminal_ids = self._normalize_fly_served_terminal_ids(
            terminal_ids
        )

    def get_fly_served_terminal_ids(self) -> List[str]:
        """返回当前由该测控站服务的飞行终端 ID 列表副本。"""
        return list(self.fly_served_terminal_ids)

    def add_fly_served_terminal(self, terminal_id: str) -> None:
        """加入一个服务飞行终端；同一 ID 不会被重复加入。"""
        normalized_terminal_id = self._normalize_fly_served_terminal_ids(
            [terminal_id]
        )[0]
        if normalized_terminal_id not in self.fly_served_terminal_ids:
            self.fly_served_terminal_ids.append(normalized_terminal_id)

    def remove_fly_served_terminal(self, terminal_id: str) -> None:
        """移除一个服务飞行终端；ID 不存在时不报错。"""
        normalized_terminal_id = self._normalize_fly_served_terminal_ids(
            [terminal_id]
        )[0]
        if normalized_terminal_id in self.fly_served_terminal_ids:
            self.fly_served_terminal_ids.remove(normalized_terminal_id)

    def get_connected_flying_terminal_ids(self) -> List[str]:
        """兼容旧接口，返回当前服务飞行终端 ID 列表副本。"""
        return self.get_fly_served_terminal_ids()

    def get_air_link_antenna_set_list(self) -> List[Dict[str, Any]]:
        """返回测控站—飞行终端链路天线套装列表副本。"""
        return list(self.air_link_antenna_set_list)

    def get_air_link_config(self) -> Dict[str, Any]:
        """返回测控站—飞行终端链路静态配置副本。"""
        return copy.deepcopy(self.air_link_config)

    def update_air_link_state(
        self,
        flying_terminal_id: str,
        link_state: Dict[str, Any],
    ) -> None:
        """
        写入一个飞行终端的当前测控链路状态。

        ``link_state`` 可保存 is_visible、is_connected、distance_m、
        elevation_deg 和 beam_id 等连接管理字段。测控站与飞行终端的
        直接链路不在本实体中保存或计算 SNR。
        """
        normalized_ids = self._normalize_flying_terminal_ids(
            [flying_terminal_id],
            "flying_terminal_id",
        )
        normalized_terminal_id = normalized_ids[0]

        if not isinstance(link_state, dict):
            raise ValueError("link_state 必须是 dict。")
        if (
            self.tracked_flying_terminal_ids
            and normalized_terminal_id not in self.tracked_flying_terminal_ids
        ):
            raise ValueError(
                "飞行终端 {} 不在测控站 {} 的允许测控列表中。".format(
                    normalized_terminal_id,
                    self.station_id,
                )
            )

        normalized_state = copy.deepcopy(link_state)
        self.air_link_state_map[normalized_terminal_id] = normalized_state

        is_connected = normalized_state.get("is_connected") is True
        if is_connected and normalized_terminal_id not in self.connected_flying_terminal_ids:
            self.connected_flying_terminal_ids.append(normalized_terminal_id)
        elif not is_connected and normalized_terminal_id in self.connected_flying_terminal_ids:
            self.connected_flying_terminal_ids.remove(normalized_terminal_id)

    def get_air_link_state(self, flying_terminal_id: str) -> Optional[Dict[str, Any]]:
        """返回指定飞行终端的当前链路状态副本；不存在时返回 None。"""
        state = self.air_link_state_map.get(flying_terminal_id)
        if state is None:
            return None
        return copy.deepcopy(state)

    def get_all_air_link_states(self) -> Dict[str, Dict[str, Any]]:
        """返回全部飞行终端链路状态的深拷贝。"""
        return copy.deepcopy(self.air_link_state_map)

    def clear_air_link_state(self, flying_terminal_id: str) -> None:
        """清除指定飞行终端的测控链路状态。"""
        self.air_link_state_map.pop(flying_terminal_id, None)
        if flying_terminal_id in self.connected_flying_terminal_ids:
            self.connected_flying_terminal_ids.remove(flying_terminal_id)

    def clear_all_air_link_states(self) -> None:
        """清除全部测控地空链路状态。"""
        self.air_link_state_map.clear()
        self.connected_flying_terminal_ids = []

    def update_position(self, time_step_s: Any) -> None:
        """
        从测控站专用位置目录读取固定位置。

        文件路径：
            Output_Files/Position/TTC_Station/{station_id}.csv

        测控站是固定地面节点，因此与 FixedTerminal 一样读取 CSV 第一行；
        这里只覆盖位置文件目录，不改变父类实现。
        """
        target_time_s = int(time_step_s)
        project_root = Path(__file__).resolve().parents[2]
        csv_path = (
            project_root
            / "Output_Files"
            / "Position"
            / self.POSITION_OUTPUT_DIR_NAME
            / "{}.csv".format(self.station_id)
        )

        if not csv_path.exists():
            raise FileNotFoundError("未找到测控站位置文件: {}".format(csv_path))

        with csv_path.open("r", encoding="utf-8-sig", newline="") as csv_file:
            reader = csv.DictReader(csv_file)
            selected_row = next(reader, None)

        if selected_row is None:
            raise ValueError("测控站位置文件没有数据行: {}".format(csv_path))

        longitude_deg = float(selected_row["Longitude"])
        latitude_deg = float(selected_row["Latitude"])
        altitude_km = float(selected_row["Altitude"])

        if self.position is not None:
            self.previous_position = copy.deepcopy(self.position)

        self.position = self._normalize_llh_position(
            {
                "coordinate_type": "llh",
                "longitude_deg": longitude_deg,
                "latitude_deg": latitude_deg,
                "altitude_m": altitude_km * 1000.0,
            }
        )
        self.current_time = target_time_s

    def __repr__(self) -> str:
        """返回便于调试的测控站摘要。"""
        return (
            "TTCStation(station_id={!r}, position={!r}, "
            "serving_satellite_id={!r}, tracked_flying_terminal_ids={!r}, "
            "fly_served_terminal_ids={!r}, is_active={!r})"
        ).format(
            self.station_id,
            self.position,
            self.serving_satellite_id,
            self.tracked_flying_terminal_ids,
            self.fly_served_terminal_ids,
            self.is_active,
        )


__all__ = ["TTCStation"]
