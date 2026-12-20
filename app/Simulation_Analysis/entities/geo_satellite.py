# -*- coding: utf-8 -*-
"""
GEOSatellite 类

根据《系统级卫星通信仿真项目：类设计草案（第一版）》实现的第一版 GEO 卫星类。
当前版本仅实现“当前简单框架下必须实现的属性和方法”，并结合当前项目已经确认的约定：
1. 当前卫星位置使用经度、纬度、高度（LLH）结构化字典表示；
2. 当前版本内部使用 tx_beam_id_map / rx_beam_id_map 分别保存发射波束和接收波束；
3. geo_subtype 字段仅作为 GEO 类型标识保留，不固化具体分类逻辑；
4. update_position 方法当前仅保留函数接口和功能说明，暂不实现具体逻辑；
5. Python 版本兼容 3.8。
"""
from pathlib import Path
import csv
import copy
from typing import Dict, List


from Simulation_Analysis.entities.transmit_beam import TransmitBeam
from Simulation_Analysis.entities.receive_beam import ReceiveBeam


class GEOSatellite(object):
    """
    GEO 卫星类。

    该类表示地球静止轨道卫星实体，用于维护卫星当前状态以及其拥有的多个波束对象。
    当前第一版主要承担以下职责：
    1. 保存卫星基础状态，例如位置、速度、当前时刻、启用状态；
    2. 保存并管理卫星持有的多个波束对象；
    3. 维护当前由该卫星服务的终端 ID 列表；
    4. 为后续接入、切换、资源分配等模块提供统一的访问接口。

    说明：
    - 当前版本仅保留 geo_subtype 字段，不固化 GEO 的具体分类逻辑；
    - update_position 接口被保留，但当前不实现具体位置更新逻辑；
    - 为了与当前项目其他实体类保持一致，位置字段统一使用 LLH 结构化字典。
    """

    def __init__(
        self,
        satellite_id,
        geo_subtype,
        position,
        velocity=None,
        current_time=None,
        tx_beam_id_map=None,
        rx_beam_id_map=None,
        served_terminal_ids=None,
        is_active=True,
        system_id=None,
    ):
        """
        初始化 GEO 卫星对象。

        输入参数：
        - satellite_id: str
            卫星唯一标识。
        - geo_subtype: str
            GEO 卫星类型标识。
            当前版本仅保留该字段，不限制具体分类方式。
        - position: dict
            当前卫星位置，采用 LLH 结构化字典：
            {
                "coordinate_type": "llh",
                "longitude_deg": float,
                "latitude_deg": float,
                "altitude_m": float,
            }
        - velocity: dict 或 None
            当前卫星的 ECEF 速度，单位为 m/s。
            格式示例：
            {
                "coordinate_type": "ecef",
                "vx_m_s": 0.2,
                "vy_m_s": -0.1,
                "vz_m_s": 0.05,
            }
            若为 None，则默认仅保留 coordinate_type 字段。
        - current_time: 任意对象
            当前卫星状态对应的仿真时刻。
            当前版本不限制其具体类型，可由调度层自行统一。
        - tx_beam_id_map: dict 或 None
            从发射波束 ID 到 TransmitBeam 对象的映射。
            示例：{"GEO_0_TxBeam_0": TransmitBeam(...)}。
            若为 None，则初始化为空字典。
        - rx_beam_id_map: dict 或 None
            从接收波束 ID 到 ReceiveBeam 对象的映射。
            示例：{"GEO_0_RxBeam_0": ReceiveBeam(...)}。
            若为 None，则初始化为空字典。
        - served_terminal_ids: list 或 None
            当前由该卫星服务的终端 ID 列表。
            若为 None，则初始化为空列表。
        - is_active: bool
            卫星是否处于启用状态。
        - system_id: str 或 None
            卫星所属系统代号。
            数据格式示例："XW"、"WB1"、"WB2"、"REL"、None。

        输出：
        - 无返回值。

        功能说明：
        - 保存当前简单框架所需的基础属性；
        - 校验位置和服务终端列表等输入参数的合法性；
        - 保存发射波束映射表和接收波束映射表。
        """
        if not isinstance(satellite_id, str) or not satellite_id:
            raise ValueError("satellite_id 必须是非空字符串。")

        if not isinstance(geo_subtype, str) or not geo_subtype:
            raise ValueError("geo_subtype 必须是非空字符串。")

        normalized_position = self._normalize_llh_position(position)
        normalized_velocity = self._normalize_velocity(velocity)

        normalized_tx_beam_id_map = self._normalize_tx_beam_id_map(tx_beam_id_map)
        normalized_rx_beam_id_map = self._normalize_rx_beam_id_map(rx_beam_id_map)

        normalized_served_terminal_ids = self._normalize_served_terminal_ids(
            served_terminal_ids
        )

        if not isinstance(is_active, bool):
            raise ValueError("is_active 必须是 bool 类型。")

        # ====================
        # 当前简单框架下必须实现的属性
        # ====================

        # 卫星唯一标识
        self.satellite_id = satellite_id

        # 卫星所属系统代号，例如 XW / WB1 / WB2 / REL
        self.system_id = system_id

        # GEO 卫星类型标识
        self.geo_subtype = geo_subtype

        # 当前卫星位置，采用 LLH 结构化字典描述
        self.position = normalized_position
        # todo start: 剩余服务时长切换 - 缓存上一时刻位置
        # 作用：保存卫星上一时刻位置，用于后续根据当前位置和上一时刻位置估算卫星运动。
        self.previous_position = None
        # todo end: 剩余服务时长切换 - 缓存上一时刻位置

        # 当前卫星速度，当前版本保留为结构化字典，具体字段格式后续再统一
        self.velocity = normalized_velocity

        # 当前状态对应的仿真时刻
        self.current_time = current_time

        # 发射波束映射表。新波束拆分流程使用该字段。
        self.tx_beam_id_map = normalized_tx_beam_id_map

        # 接收波束映射表。新波束拆分流程使用该字段。
        self.rx_beam_id_map = normalized_rx_beam_id_map

        # 当前由该卫星服务的终端 ID 列表
        self.served_terminal_ids = normalized_served_terminal_ids

        # 卫星是否处于启用状态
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
        - 用于检查经度、纬度、高度等数值型字段；
        - 若输入值无法转换为浮点数，则抛出异常。
        """
        try:
            float(value)
        except (TypeError, ValueError):
            raise ValueError("{} 必须为数值。".format(field_name))

    def _normalize_llh_position(self, position_dict):
        """
        校验并规范化经度、纬度、高度位置字典。

        输入参数：
        - position_dict: dict
            原始位置字典。

        输出：
        - dict
            标准化后的 LLH 位置字典。

        功能说明：
        - 统一当前版本卫星位置字段的数据格式；
        - 校验经度、纬度、高度字段的存在性与取值合法性；
        - 约束经度范围为 [-180, 180]，纬度范围为 [-90, 90]。
        """
        if not isinstance(position_dict, dict):
            raise ValueError("position 必须为 dict。")

        coordinate_type = position_dict.get("coordinate_type")
        if coordinate_type != "llh":
            raise ValueError("position['coordinate_type'] 必须为 'llh'。")

        required_keys = ["longitude_deg", "latitude_deg", "altitude_m"]
        for key in required_keys:
            if key not in position_dict:
                raise ValueError("position 缺少必要键：{}。".format(key))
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

    def _normalize_velocity(self, velocity):
        """
        校验并规范化速度字段。

        输入参数：
        - velocity: dict 或 None
            原始速度字段。

        输出：
        - dict
            标准化后的 ECEF 速度字典。
            格式示例：
            {
                "coordinate_type": "ecef",
                "vx_m_s": 0.2,
                "vy_m_s": -0.1,
                "vz_m_s": 0.05,
            }

        功能说明：
        - 当前版本中要求速度字段为结构化字典；
        - GEO 卫星速度坐标系固定为 ECEF；
        - 为适配后续位置文件格式，当前不强制固定速度字典中的键集合；
        - 若未提供速度，则返回仅含 coordinate_type 的字典。

        实现思路：
        - 深拷贝原始速度字典，避免修改调用方传入的数据；
        - 输入未指定 coordinate_type 时补充 "ecef"；
        - 输入指定其他坐标系时立即报告数据错误。
        """
        # todo start: 多普勒频移计算 - 阶段4固定 GEO 卫星速度坐标系标识
        if velocity is None:
            return {"coordinate_type": "ecef"}

        if not isinstance(velocity, dict):
            raise ValueError("velocity 必须为 dict 或 None。")

        normalized_velocity = copy.deepcopy(velocity)
        for key in normalized_velocity.keys():
            if not isinstance(key, str) or not key:
                raise ValueError("velocity 中的键必须是非空字符串。")

        coordinate_type = normalized_velocity.get("coordinate_type")
        if coordinate_type is not None and coordinate_type != "ecef":
            raise ValueError("GEO 卫星 velocity['coordinate_type'] 必须为 'ecef'。")
        normalized_velocity["coordinate_type"] = "ecef"
        # todo end: 多普勒频移计算 - 阶段4固定 GEO 卫星速度坐标系标识

        return normalized_velocity


    def _normalize_tx_beam_id_map(self, tx_beam_id_map):
        """
        整理发射波束映射表。

        输入参数：
        - tx_beam_id_map: dict 或 None
            发射波束 ID 到 TransmitBeam 对象的映射。
            示例：{"GEO_0_TxBeam_0": TransmitBeam(...)}。

        返回值：
        - dict
            整理后的发射波束映射表。
            示例：{"GEO_0_TxBeam_0": TransmitBeam(...)}。

        功能和思路：
        - 当前阶段只为卫星对象增加发射波束容器；
        - 若输入为 None，则返回空字典；
        - 若输入为 dict，则复制一份作为卫星内部映射表。
        """
        if tx_beam_id_map is None:
            return {}

        return dict(tx_beam_id_map)

    def _normalize_rx_beam_id_map(self, rx_beam_id_map):
        """
        整理接收波束映射表。

        输入参数：
        - rx_beam_id_map: dict 或 None
            接收波束 ID 到 ReceiveBeam 对象的映射。
            示例：{"GEO_0_RxBeam_0": ReceiveBeam(...)}。

        返回值：
        - dict
            整理后的接收波束映射表。
            示例：{"GEO_0_RxBeam_0": ReceiveBeam(...)}。

        功能和思路：
        - 当前阶段只为卫星对象增加接收波束容器；
        - 若输入为 None，则返回空字典；
        - 若输入为 dict，则复制一份作为卫星内部映射表。
        """
        if rx_beam_id_map is None:
            return {}

        return dict(rx_beam_id_map)

    def _normalize_served_terminal_ids(self, served_terminal_ids):
        """
        校验并规范化服务终端 ID 列表。

        输入参数：
        - served_terminal_ids: list 或 None
            原始服务终端 ID 列表。

        输出：
        - list
            去重并保持原有顺序后的终端 ID 列表。

        功能说明：
        - 统一卫星对象对服务终端列表的存储方式；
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

    def update_position(self, time_step_s):
        """
        按时间步更新 GEO 卫星位置和 ECEF 速度。

        输入参数：
        - time_step_s: float
            当前仿真时间，单位为秒。
            格式示例：0、1、2。

        输出参数：
        - 无。

        返回值：
        - None
            格式示例：None。

        功能说明：
        - 该方法用于在仿真推进过程中更新 GEO 卫星当前位置、速度以及相关时刻状态；
        - 从本地位置文件读取指定时刻的 GEO 卫星状态；
        - CSV 中 vx、vy、vz 为 ECEF 速度，单位 km/s，对象内统一保存为 m/s；
        - CSV 中的 speed 字段不参与读取、校验或状态更新。

        实现思路：
        - CSV 第 0 行数据对应第 0 秒，按目标秒数选取一行；
        - 从同一行读取 Longitude、Latitude、Altitude 和 vx、vy、vz；
        - 位置高度由 km 转换为 m，三个速度分量由 km/s 转换为 m/s；
        - 完成位置和速度规范化后，再同步写入对象状态及当前时刻。
        """
        target_time_s = int(time_step_s)

        project_root = Path(__file__).resolve().parents[2]
        csv_path = (
                project_root
                / "Output_Files"
                / "Position"
                / "GEO_Satellite"
                / f"{self.satellite_id}.csv"
        )

        if not csv_path.exists():
            raise FileNotFoundError("未找到卫星位置文件: {}".format(csv_path))

        selected_row = None

        with csv_path.open("r", encoding="utf-8-sig", newline="") as csv_file:
            reader = csv.DictReader(csv_file)

            # for row in reader:
            #     if int(float(row["Time"])) == target_time_s:
            #         selected_row = row
            #         break

            # 核心修改：使用 enumerate 遍历，不再解析 "Time" 列
            # 假设 CSV 数据是严格按时间顺序排列的，第 0 行数据对应第 0 秒
            for i, row in enumerate(reader):
                if i == target_time_s:
                    selected_row = row
                    break

        # todo start: 多普勒频移计算 - 阶段8校验卫星状态行并读取 ECEF 速度
        if selected_row is None:
            raise ValueError(
                "卫星位置文件 {} 中未找到第 {} 秒数据。".format(
                    csv_path,
                    target_time_s,
                )
            )

        longitude_deg = float(selected_row["Longitude"])
        latitude_deg = float(selected_row["Latitude"])
        altitude_km = float(selected_row["Altitude"])
        vx_m_s = float(selected_row["vx"]) * 1000.0
        vy_m_s = float(selected_row["vy"]) * 1000.0
        vz_m_s = float(selected_row["vz"]) * 1000.0

        updated_position = self._normalize_llh_position(
            {
                "coordinate_type": "llh",
                "longitude_deg": longitude_deg,
                "latitude_deg": latitude_deg,
                "altitude_m": altitude_km * 1000.0,
            }
        )
        updated_velocity = self._normalize_velocity(
            {
                "coordinate_type": "ecef",
                "vx_m_s": vx_m_s,
                "vy_m_s": vy_m_s,
                "vz_m_s": vz_m_s,
            }
        )
        # todo end: 多普勒频移计算 - 阶段8校验卫星状态行并读取 ECEF 速度

        # todo start: 剩余服务时长切换 - 更新上一时刻位置
        # 作用：在写入新位置前保存旧位置，供剩余服务时长计算使用。
        if self.position is not None:
            self.previous_position = copy.deepcopy(self.position)
        # todo end: 剩余服务时长切换 - 更新上一时刻位置

        # todo start: 多普勒频移计算 - 阶段8同步写入卫星位置与速度
        self.position = updated_position
        self.velocity = updated_velocity
        self.current_time = target_time_s
        # todo end: 多普勒频移计算 - 阶段8同步写入卫星位置与速度


    def get_position(self):
        """
        返回当前卫星位置。

        输入参数：
        - 无。

        输出：
        - dict
            当前卫星位置的 LLH 结构化字典副本。

        功能说明：
        - 为几何计算、覆盖判断、接入选择等模块提供统一的位置读取接口；
        - 返回副本以避免外部代码直接修改内部状态。
        """
        return copy.deepcopy(self.position)

    def get_system_id(self):
        """
        输入参数：
        - 无。
        返回值：
        - str 或 None
            当前卫星所属系统代号。
            数据格式示例："XW"、"WB1"、"WB2"、"REL"、None。
        功能和思路：
        - 为调度层和后续业务规则提供统一的系统归属读取接口；
        - 当前阶段仅返回构造时保存的 system_id。
        """
        return copy.deepcopy(self.system_id)

    def get_subtype(self):
        """
        输入参数：
        - 无。

        返回值：
        - str
            当前 GEO 卫星子类型。
            数据格式示例："geo"。

        功能和思路：
        - 为上层链路预算和方向图路径选择提供统一的卫星子类型读取接口；
        - 对 GEO 卫星而言，subtype 对应初始化阶段保存的 geo_subtype；
        - 返回副本以避免外部代码直接修改对象内部状态。
        """
        return copy.deepcopy(self.geo_subtype)

    # todo start: 多普勒频移计算 - 阶段4明确 GEO 卫星速度读取接口
    def get_velocity(self):
        """
        返回当前卫星的 ECEF 速度。

        输入参数：
        - 无。

        返回值：
        - dict
            当前卫星 ECEF 速度字典的副本，速度分量单位为 m/s。
            格式示例：
            {
                "coordinate_type": "ecef",
                "vx_m_s": 0.2,
                "vy_m_s": -0.1,
                "vz_m_s": 0.05,
            }

        功能说明：
        - 为后续轨迹分析和多普勒频移计算提供统一的速度读取接口；
        - coordinate_type 固定为 "ecef"；
        - 返回副本以避免外部代码直接修改内部状态。

        实现思路：
        - 直接返回 self.velocity 的深拷贝。
        """
        return copy.deepcopy(self.velocity)
    # todo end: 多普勒频移计算 - 阶段4明确 GEO 卫星速度读取接口


    def get_all_beams(self):
        """
        返回该卫星全部波束对象。

        输入参数：
        - 无。

        输出：
        - list
            由全部 Beam 对象组成的列表。

        功能说明：
        - 为遍历全部波束的场景提供统一接口；
        - 例如候选波束筛选、资源统计、覆盖分析等；
        - 当前版本仍保留 beam_id_map 兼容旧逻辑波束查询，本方法按需从映射中生成列表返回。
        """
        return list(self.beam_id_map.values())

    def get_tx_beam(self, tx_beam_id):
        """
        根据发射波束 ID 返回发射波束对象。

        输入参数：
        - tx_beam_id: str
            发射波束 ID。
            示例："GEO_0_TxBeam_0"。

        返回值：
        - TransmitBeam 或 None
            找到时返回发射波束对象，找不到时返回 None。
            示例：TransmitBeam(...)。

        功能和思路：
        - 基于 tx_beam_id_map 做快速查询；
        - 该接口供后续下行波束分配、波束释放和下行 SNR 计算使用。
        """
        return self.tx_beam_id_map.get(tx_beam_id)

    def get_rx_beam(self, rx_beam_id):
        """
        根据接收波束 ID 返回接收波束对象。

        输入参数：
        - rx_beam_id: str
            接收波束 ID。
            示例："GEO_0_RxBeam_0"。

        返回值：
        - ReceiveBeam 或 None
            找到时返回接收波束对象，找不到时返回 None。
            示例：ReceiveBeam(...)。

        功能和思路：
        - 基于 rx_beam_id_map 做快速查询；
        - 该接口供后续上行接收波束选择、波束释放和上行 SNR 计算使用。
        """
        return self.rx_beam_id_map.get(rx_beam_id)

    def get_all_tx_beams(self):
        """
        返回该卫星全部发射波束对象。

        输入参数：
        - 无。

        返回值：
        - list
            由全部 TransmitBeam 对象组成的列表。
            示例：[TransmitBeam(...), TransmitBeam(...)]。

        功能和思路：
        - 从 tx_beam_id_map 中生成列表返回；
        - 该接口用于遍历候选发射波束或统计发射波束资源。
        """
        return list(self.tx_beam_id_map.values())

    def get_all_rx_beams(self):
        """
        返回该卫星全部接收波束对象。

        输入参数：
        - 无。

        返回值：
        - list
            由全部 ReceiveBeam 对象组成的列表。
            示例：[ReceiveBeam(...), ReceiveBeam(...)]。

        功能和思路：
        - 从 rx_beam_id_map 中生成列表返回；
        - 该接口用于遍历候选接收波束或统计接收波束资源。
        """
        return list(self.rx_beam_id_map.values())

    def add_served_terminal(self, terminal_id):
        """
        将终端加入该卫星服务列表。

        输入参数：
        - terminal_id: str
            终端唯一标识。

        输出：
        - 无返回值。

        功能说明：
        - 用于在接入建立或切换完成后，将终端登记到当前卫星服务列表；
        - 若终端已存在于列表中，则不重复添加。
        """
        if not isinstance(terminal_id, str) or not terminal_id:
            raise ValueError("terminal_id 必须是非空字符串。")

        if terminal_id not in self.served_terminal_ids:
            self.served_terminal_ids.append(terminal_id)

    def remove_served_terminal(self, terminal_id):
        """
        将终端从该卫星服务列表移除。

        输入参数：
        - terminal_id: str
            终端唯一标识。

        输出：
        - 无返回值。

        功能说明：
        - 用于在终端离开、断链或切换到其他卫星后，将其从当前卫星服务列表中移除；
        - 若终端不在列表中，则保持现有状态不变。
        """
        if not isinstance(terminal_id, str) or not terminal_id:
            raise ValueError("terminal_id 必须是非空字符串。")

        if terminal_id in self.served_terminal_ids:
            self.served_terminal_ids.remove(terminal_id)

    def __repr__(self):
        """
        返回对象的可读字符串表示。

        输入参数：
        - 无。

        输出：
        - str
            当前对象的简要描述字符串。

        功能说明：
        - 便于调试、日志输出与对象检查。
        """
        return (
            "GEOSatellite(satellite_id={!r}, system_id={!r}, geo_subtype={!r}, "
            "position={!r}, current_time={!r}, tx_beam_count={!r}, "
            "rx_beam_count={!r}, is_active={!r})"
        ).format(
            self.satellite_id,
            self.system_id,
            self.geo_subtype,
            self.position,
            self.current_time,
            len(self.tx_beam_id_map),
            len(self.rx_beam_id_map),
            self.is_active,
        )
