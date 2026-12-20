# -*- coding: utf-8 -*-
"""
GroundStation 类

根据《系统级卫星通信仿真项目：类设计草案（第一版）》实现的第一版地面站类。
当前版本仅实现“当前简单框架下必须实现的属性和方法”，并结合当前项目已经确认的约定：
1. 当前实体位置统一使用经度、纬度、高度（LLH）结构化字典表示；
2. GroundStation 当前主要承担基础状态保存职责，暂不参与主接入逻辑；
3. update_position 方法保留统一接口，当前实现为空操作；
4. Python 版本兼容 3.8。
"""

from pathlib import Path
import copy
import csv
import math
from Simulation_Analysis.models.antenna_model import AntennaModel


class GroundStation(object):
    """
    地面站类。

    该类表示地面站对象，用于维护地面站当前状态以及其关联的天线模型。
    当前第一版主要承担以下职责：
    1. 保存地面站基础状态，例如位置、姿态、当前时刻、启用状态；
    2. 保存地面站发射功率和接收噪声温度等基础链路参数；
    3. 持有并返回地面站关联的天线模型对象；
    4. 为后续星地接入、回传链路和资源调度模块提供统一接口。

    说明：
    - 当前版本中，GroundStation 暂不参与主接入逻辑；
    - 当前版本中，地面站位置通常不随时间变化，但仍保留 update_position 接口以保持调度统一；
    - 为与当前项目其他类保持一致，位置字段统一使用 LLH 结构化字典。
    """

    def __init__(
        self,
        station_id,
        position,
        system_id=None,
        attitude=None,
        tx_antenna_model=None,
        rx_antenna_model=None,
        tx_power_dbw=0.0,
        noise_temperature_k=290.0,
        current_time=None,
        is_active=True,
        *,
        max_eirp_dbw=None,
        max_g_over_t_db_per_k=None,
    ):
        """
        初始化地面站对象。

        输入参数：
        - station_id: str
            地面站唯一标识。
        - position: dict
            当前地面站位置，采用 LLH 结构化字典：
            {
                "coordinate_type": "llh",
                "longitude_deg": float,
                "latitude_deg": float,
                "altitude_m": float,
            }
        - system_id: str 或 None
            地面站所属系统代号。
            数据格式示例："XW"、"WB1"、"WB2"、"REL"、None。
        - attitude: dict 或 None
            当前地面站姿态信息。
            当前简单版本中可仅保存基础姿态字段。
            若为 None，则默认初始化为空字典。
        - tx_antenna_model: AntennaModel
            地面站关联的发射天线模型对象。
            格式示例：AntennaModel(...)
        - rx_antenna_model: AntennaModel
            地面站关联的接收天线模型对象。
            格式示例：AntennaModel(...)
        - tx_power_dbw: float
            地面站发射功率，单位为 dBW。
        - noise_temperature_k: float
            地面站接收噪声温度，单位为 K。
        - current_time: 任意对象
            当前地面站状态对应的仿真时刻。
            当前版本不限制其具体类型，可由调度层自行统一。
        - is_active: bool
            地面站是否处于启用状态。
        - max_eirp_dbw: float 或 None
            独立配置的地面站最大 EIRP，单位为 dBW。None 表示未配置。
        - max_g_over_t_db_per_k: float 或 None
            独立配置的地面站最大 G/T，单位为 dB/K。None 表示未配置。

        输出：
        - 无返回值。

        功能说明：
        - 保存当前简单框架所需的基础属性；
        - 校验位置、姿态、功率、噪声温度及天线模型字段的合法性；
        - 为后续星地接入、馈电链路和调度模块提供统一的地面站对象接口。
        """
        if not isinstance(station_id, str) or not station_id:
            raise ValueError("station_id 必须是非空字符串。")
        if system_id is not None and (not isinstance(system_id, str) or not system_id):
            raise ValueError("system_id 必须是非空字符串或 None。")

        normalized_position = self._normalize_llh_position(position)
        normalized_attitude = self._normalize_attitude(attitude)

        self._validate_number(tx_power_dbw, "tx_power_dbw")
        self._validate_number(noise_temperature_k, "noise_temperature_k")

        if float(noise_temperature_k) <= 0.0:
            raise ValueError("noise_temperature_k 必须为正数。")

        for field_name, value in (
            ("max_eirp_dbw", max_eirp_dbw),
            ("max_g_over_t_db_per_k", max_g_over_t_db_per_k),
        ):
            if value is not None:
                self._validate_number(value, field_name)
                if not math.isfinite(float(value)):
                    raise ValueError("{} 必须为有限数值。".format(field_name))

        if not isinstance(tx_antenna_model, AntennaModel):
            raise ValueError("tx_antenna_model 必须是 AntennaModel 类型对象。")
        if not isinstance(rx_antenna_model, AntennaModel):
            raise ValueError("rx_antenna_model 必须是 AntennaModel 类型对象。")

        if not isinstance(is_active, bool):
            raise ValueError("is_active 必须是 bool 类型。")

        # ====================
        # 当前简单框架下必须实现的属性
        # ====================

        # 地面站唯一标识
        self.station_id = station_id

        # 地面站所属系统代号，示例："XW"、"WB1"、"WB2"、"REL"
        self.system_id = system_id

        # 当前地面站位置，采用 LLH 结构化字典描述
        self.position = normalized_position
        # todo start: 剩余服务时长切换 - 缓存上一时刻位置
        # 作用：保存对象上一时刻位置，用于后续根据当前位置和上一时刻位置估算相对运动。
        self.previous_position = None
        # todo end: 剩余服务时长切换 - 缓存上一时刻位置

        # 当前地面站姿态信息
        self.attitude = normalized_attitude

        # 地面站关联的发射天线模型对象
        self.tx_antenna_model = tx_antenna_model

        # 地面站关联的接收天线模型对象
        self.rx_antenna_model = rx_antenna_model

        # 地面站发射功率，单位为 dBW
        self.tx_power_dbw = float(tx_power_dbw)

        # 地面站接收噪声温度，单位为 K
        self.noise_temperature_k = float(noise_temperature_k)

        self.max_eirp_dbw = None if max_eirp_dbw is None else float(max_eirp_dbw)
        self.max_g_over_t_db_per_k = (
            None if max_g_over_t_db_per_k is None else float(max_g_over_t_db_per_k)
        )

        # 当前状态对应的仿真时刻
        self.current_time = current_time

        # 地面站是否处于启用状态
        self.is_active = is_active

        # todo: 地面站初始接入新增字段开始
        # 为复用终端初始接入链路提供统一 ID，不替代 station_id。
        self.terminal_id = station_id

        # 当前接入服务状态。地面站本阶段只做初始接入，不做切换和波束分配。
        self.serving_satellite_id = None
        self.serving_downlink_tx_beam_id = None
        self.serving_uplink_rx_beam_id = None
        # 地面站当前不分配信令波束；以下字段用于兼容通用服务关系清理接口。
        self.serving_downlink_signaling_tx_beam_id = None
        self.serving_uplink_signaling_rx_beam_id = None

        self.candidate_satellite_ids = []
        self.current_elevation_deg = None
        self.current_distance_m = None
        self.current_downlink_snr_db = None
        self.current_downlink_eirp_dbw = None
        self.current_downlink_g_over_t_db_per_k = None
        self.current_downlink_tx_gain_db = None
        self.current_downlink_rx_gain_db = None
        self.current_downlink_path_loss_db = None
        self.state = "IDLE"
        # todo: 地面站初始接入新增字段结束

        # todo: 地面站切换新增字段开始
        self.handover_flag = False
        # todo: 地面站切换新增字段结束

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
        - 用于检查经度、纬度、高度、功率、噪声温度和时间步长等数值型字段；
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
        - 统一当前版本地面站位置字段的数据格式；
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

    def _normalize_attitude(self, attitude):
        """
        校验并规范化姿态字段。

        输入参数：
        - attitude: dict 或 None
            原始姿态字段。

        输出：
        - dict
            标准化后的姿态字典。

        功能说明：
        - 当前版本中仅要求 attitude 为结构化字典；
        - 为后续引入方位角、俯仰角、极化方向等信息保留兼容空间；
        - 若未提供姿态，则返回空字典作为默认值。
        """
        if attitude is None:
            return {}

        if not isinstance(attitude, dict):
            raise ValueError("attitude 必须为 dict 或 None。")

        normalized_attitude = copy.deepcopy(attitude)
        for key in normalized_attitude.keys():
            if not isinstance(key, str) or not key:
                raise ValueError("attitude 中的键必须是非空字符串。")

        return normalized_attitude

    def update_position(self, time_step_s):
        """
        按时间步更新地面站位置。

        输入参数：
        - time_step_s: float
            仿真时间步长，单位为秒。

        输出：
        - 无返回值。

        功能说明：
        - 对于地面站，当前位置通常不随时间变化，因此从本地位置文件中读取第一秒时的地面站位置。
        """

        target_time_s = int(time_step_s)

        project_root = Path(__file__).resolve().parents[2]
        csv_path = (
                project_root
                / "Output_Files"
                / "Position"
                / "GroundStation"
                / f"{self.station_id}.csv"
        )

        if not csv_path.exists():
            raise FileNotFoundError("未找到地面站位置文件: {}".format(csv_path))

        selected_row = None

        with csv_path.open("r", encoding="utf-8-sig", newline="") as csv_file:
            reader = csv.DictReader(csv_file)

            # for row in reader:
            #     if int(float(row["Time"])) == target_time_s:
            #         selected_row = row
            #         break

            # 地面站的位置是固定的，直接读取第一行数据
            selected_row = next(reader)

        longitude_deg = float(selected_row["Longitude"])
        latitude_deg = float(selected_row["Latitude"])
        altitude_km = float(selected_row["Altitude"])

        # todo start: 剩余服务时长切换 - 更新上一时刻位置
        # 作用：在写入新位置前保存旧位置，供剩余服务时长计算使用。
        if self.position is not None:
            self.previous_position = copy.deepcopy(self.position)
        # todo end: 剩余服务时长切换 - 更新上一时刻位置

        self.position = self._normalize_llh_position(
            {
                "coordinate_type": "llh",
                "longitude_deg": longitude_deg,
                "latitude_deg": latitude_deg,
                "altitude_m": altitude_km * 1000.0,
            }
        )
        self.current_time = target_time_s

        # self._validate_number(time_step_s, "time_step_s")
        # return None

    def get_position(self):
        """
        返回当前位置。

        输入参数：
        - 无。

        输出：
        - dict
            当前地面站位置的 LLH 结构化字典副本。

        功能说明：
        - 为几何计算、链路预算和星地可视性判断提供统一的位置读取接口；
        - 返回副本以避免外部代码直接修改内部状态。
        """

        return copy.deepcopy(self.position)

    def get_system_id(self):
        """
        返回地面站所属系统代号。

        输入参数：
        - 无。

        返回值：
        - str 或 None
            当前地面站所属系统代号。
            数据格式示例："XW"、"WB1"、"WB2"、"REL"、None。

        功能说明：
        - 为场景装配、接入选择、链路计算和后续按系统统计提供统一的地面站系统读取接口。

        实现思路：
        - 直接返回初始化阶段写入的 system_id；当前方法不修改对象内部状态。
        """
        return self.system_id

    # todo: 地面站初始接入新增接口开始
    def get_terminal_id(self):
        """
        返回用于复用终端接入链路的统一 ID。
        """
        return self.terminal_id

    def get_serving_satellite_id(self):
        """
        返回当前服务卫星 ID；未接入时返回 None。
        """
        return self.serving_satellite_id

    def set_serving_satellite(self, satellite_id):
        """
        写入当前服务卫星 ID；传入 None 表示清空服务卫星。
        """
        if satellite_id is not None and (not isinstance(satellite_id, str) or satellite_id == ""):
            raise ValueError("satellite_id 必须为非空字符串或 None。")
        self.serving_satellite_id = satellite_id

    def set_serving_downlink_signaling_tx_beam_id(self, tx_beam_id):
        """
        设置当前服务下行信令发射波束 ID。

        输入参数：
        - tx_beam_id: str 或 None
            下行信令发射波束 ID。
            格式示例："LEO_Polar_0_0_TxBeam_4"。
            当传入 None 时，表示清空当前服务下行信令发射波束关联。

        返回值：
        - None
            数据格式示例：None。

        功能说明：
        - 地面站当前不参与波束分配，本方法仅用于兼容通用服务关系清理接口；
        - 仅记录或清空地面站对象上的下行信令发射波束 ID。

        实现思路：
        - 若输入不是 None，则校验其为非空字符串；
        - 校验通过后直接写入 serving_downlink_signaling_tx_beam_id。
        """
        if tx_beam_id is not None and (not isinstance(tx_beam_id, str) or tx_beam_id == ""):
            raise ValueError("tx_beam_id 必须为非空字符串或 None。")
        self.serving_downlink_signaling_tx_beam_id = tx_beam_id

    def set_serving_uplink_signaling_rx_beam_id(self, rx_beam_id):
        """
        设置当前服务上行信令接收波束 ID。

        输入参数：
        - rx_beam_id: str 或 None
            上行信令接收波束 ID。
            格式示例："LEO_Polar_0_0_RxBeam_4"。
            当传入 None 时，表示清空当前服务上行信令接收波束关联。

        返回值：
        - None
            数据格式示例：None。

        功能说明：
        - 地面站当前不参与波束分配，本方法仅用于兼容通用服务关系清理接口；
        - 仅记录或清空地面站对象上的上行信令接收波束 ID。

        实现思路：
        - 若输入不是 None，则校验其为非空字符串；
        - 校验通过后直接写入 serving_uplink_signaling_rx_beam_id。
        """
        if rx_beam_id is not None and (not isinstance(rx_beam_id, str) or rx_beam_id == ""):
            raise ValueError("rx_beam_id 必须为非空字符串或 None。")
        self.serving_uplink_signaling_rx_beam_id = rx_beam_id

    def get_serving_downlink_signaling_tx_beam_id(self):
        """
        返回当前服务下行信令发射波束 ID。

        输入参数：
        - 无。

        返回值：
        - str 或 None
            当前服务下行信令发射波束 ID；若尚未分配，则返回 None。
            格式示例："LEO_Polar_0_0_TxBeam_4"。

        功能说明：
        - 地面站当前不参与波束分配，本方法仅用于兼容通用服务关系清理接口；
        - 为 XW 信令波束侧服务关系清理提供统一读取接口。

        实现思路：
        - 直接返回对象中保存的 serving_downlink_signaling_tx_beam_id。
        """
        return self.serving_downlink_signaling_tx_beam_id

    def get_serving_uplink_signaling_rx_beam_id(self):
        """
        返回当前服务上行信令接收波束 ID。

        输入参数：
        - 无。

        返回值：
        - str 或 None
            当前服务上行信令接收波束 ID；若尚未分配，则返回 None。
            格式示例："LEO_Polar_0_0_RxBeam_4"。

        功能说明：
        - 地面站当前不参与波束分配，本方法仅用于兼容通用服务关系清理接口；
        - 为 XW 信令波束侧服务关系清理提供统一读取接口。

        实现思路：
        - 直接返回对象中保存的 serving_uplink_signaling_rx_beam_id。
        """
        return self.serving_uplink_signaling_rx_beam_id

    def update_terminal_state(self):
        """
        复用终端接入写回接口，将地面站标记为已接入。
        """
        self.state = "CONNECTED"

    def clear_terminal_state(self):
        """
        清空地面站接入状态，将其恢复为未接入。
        """
        self.state = "IDLE"

    def set_current_elevation_deg(self, elevation_deg):
        """
        写入当前服务卫星相对地面站的仰角；传入 None 表示清空。
        """
        if elevation_deg is None:
            self.current_elevation_deg = None
            return
        self._validate_number(elevation_deg, "elevation_deg")
        self.current_elevation_deg = float(elevation_deg)

    def get_current_elevation_deg(self):
        """
        返回当前服务卫星相对地面站的仰角。
        """
        return self.current_elevation_deg

    def set_current_distance_m(self, distance_m):
        """
        写入当前服务卫星到地面站的距离；传入 None 表示清空。
        """
        if distance_m is None:
            self.current_distance_m = None
            return
        self._validate_number(distance_m, "distance_m")
        self.current_distance_m = float(distance_m)

    def set_current_downlink_snr_db(self, snr_db):
        """
        写入当前下行 SNR；地面站本阶段不计算 SNR，主要用于通用清理接口写入 None。
        """
        if snr_db is None:
            self.current_downlink_snr_db = None
            return
        self._validate_number(snr_db, "snr_db")
        self.current_downlink_snr_db = float(snr_db)
    # todo: 地面站初始接入新增接口结束

    # todo: 地面站切换新增接口开始
    def set_handover_flag(self, handover_flag):
        """
        设置当前时间步的切换标志。
        """
        if not isinstance(handover_flag, bool):
            raise TypeError("handover_flag must be bool.")
        self.handover_flag = handover_flag

    def get_handover_flag(self):
        """
        返回当前时间步的切换标志。
        """
        return self.handover_flag
    # todo: 地面站切换新增接口结束

    def get_attitude(self):
        """
        返回当前姿态。

        输入参数：
        - 无。

        输出：
        - dict
            当前地面站姿态字典的副本。

        功能说明：
        - 为后续天线指向、极化建模和站点状态分析提供统一接口；
        - 返回副本以避免外部代码直接修改内部状态。
        """
        return copy.deepcopy(self.attitude)

    def get_max_eirp_dbw(self):
        """返回配置中的最大 EIRP（dBW），未配置时返回 None。"""
        return self.max_eirp_dbw

    def get_max_g_over_t_db_per_k(self):
        """返回配置中的最大 G/T（dB/K），未配置时返回 None。"""
        return self.max_g_over_t_db_per_k

    def get_tx_antenna_model(self):
        """
        返回地面站发射天线模型。

        输入参数：
        - 无。

        返回值：
        - AntennaModel
            当前地面站关联的发射天线模型对象。
            格式示例：AntennaModel(...)

        功能说明：
        - 为后续上行链路预算、发射增益计算和站点资源调度模块提供发射天线模型。

        实现思路：
        - 直接返回初始化阶段写入的 tx_antenna_model 对象。
        """
        return self.tx_antenna_model

    def get_rx_antenna_model(self):
        """
        返回地面站接收天线模型。

        输入参数：
        - 无。

        返回值：
        - AntennaModel
            当前地面站关联的接收天线模型对象。
            格式示例：AntennaModel(...)

        功能说明：
        - 为后续下行或回传接收链路预算、接收增益计算和站点资源调度模块提供接收天线模型。

        实现思路：
        - 直接返回初始化阶段写入的 rx_antenna_model 对象。
        """
        return self.rx_antenna_model
