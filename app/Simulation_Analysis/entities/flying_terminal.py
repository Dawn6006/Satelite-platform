# -*- coding: utf-8 -*-
"""
FlyingTerminal 类

根据《系统级卫星通信仿真项目：类设计草案（第一版）》实现的第一版飞行终端类。
当前版本仅实现“当前简单框架下必须实现的属性和方法”，并结合当前项目已经确认的约定：
1. 当前终端位置使用经度、纬度、高度（LLH）结构化字典表示；
2. 去掉 mobility_params 属性，后续终端轨迹状态由本地轨迹文件驱动；
3. update_position 方法当前仅保留函数接口和功能说明，暂不实现具体逻辑；
4. Python 版本兼容 3.8。
"""
import sys
from pathlib import Path
import copy
import math
import csv

# 自动获取项目根目录（无需手动修改）
PROJECT_ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

import Config.analysis_config as analysis_config
from Simulation_Analysis.models.antenna_model import AntennaModel
from Simulation_Analysis.models.deviation_model import generate_attitude_deviation
from Simulation_Analysis.utils import tool


class FlyingTerminal(object):
    """
    飞行终端类。

    该类表示空中移动终端对象，用于维护终端当前状态以及其与服务卫星、
    下行发射波束、上行接收波束之间的关联关系。当前第一版主要承担以下职责：
    1. 保存终端基础状态，例如位置、速度、姿态、当前时刻、启用状态；
    2. 保存当前服务卫星 ID、服务下行发射波束 ID 与服务上行接收波束 ID；
    3. 保存候选卫星集合以及链路评估结果，例如仰角、距离、下行 SNR；
    4. 持有并返回终端关联的多套天线对象；
    5. 为后续接入、切换和链路计算模块提供统一接口。

    说明：
    - 当前版本不拥有 Beam 子对象；
    - 当前版本去掉 mobility_params 属性，后续位置更新由外部轨迹文件驱动；
    - update_position 接口被保留，但当前不实现具体更新逻辑。
    """


    def __init__(
        self,
        terminal_id,
        position,

        antenna_set_list,

        velocity=None,
        attitude=None,

        launch_azimuth_deg=0.0,
        launch_point_longitude_deg=None,
        launch_point_latitude_deg=None,

        current_time=None,
        serving_satellite_id=None,
        serving_downlink_tx_beam_id=None,
        serving_uplink_rx_beam_id=None,
        serving_downlink_signaling_tx_beam_id=None,
        serving_uplink_signaling_rx_beam_id=None,
        candidate_satellite_ids=None,
        current_elevation_deg=None,
        current_distance_m=None,

        current_downlink_snr_db=None,
        current_downlink_eirp_dbw=None,
        current_downlink_g_over_t_db_per_k=None,
        current_downlink_tx_gain_db=None,
        current_downlink_rx_gain_db=None,
        current_downlink_path_loss_db=None,

        current_downlink_signaling_snr_db=None,
        current_downlink_signaling_eirp_dbw=None,
        current_downlink_signaling_g_over_t_db_per_k=None,
        current_downlink_signaling_tx_gain_db=None,
        current_downlink_signaling_rx_gain_db=None,
        current_downlink_signaling_path_loss_db=None,

        current_uplink_snr_db=None,
        current_uplink_eirp_dbw=None,
        current_uplink_g_over_t_db_per_k=None,
        current_uplink_tx_gain_db=None,
        current_uplink_rx_gain_db=None,
        current_uplink_path_loss_db=None,

        current_uplink_signaling_snr_db=None,
        current_uplink_signaling_eirp_dbw=None,
        current_uplink_signaling_g_over_t_db_per_k=None,
        current_uplink_signaling_tx_gain_db=None,
        current_uplink_signaling_rx_gain_db=None,
        current_uplink_signaling_path_loss_db=None,

        bandwidth_demand_map=None,
        bandwidth_allocation_map=None,

        tx_power_dbw=0.0,

        max_eirp_dbw=None,
        noise_temperature_k=290.0,
        is_active=True,
        max_g_over_t_db_per_k=None,

        # todo start: 多普勒频移计算 - 阶段3新增四类链路结果初始化参数
        current_downlink_doppler_shift_hz=None,
        current_downlink_signaling_doppler_shift_hz=None,
        current_uplink_doppler_shift_hz=None,
        current_uplink_signaling_doppler_shift_hz=None,
        # todo end: 多普勒频移计算 - 阶段3新增四类链路结果初始化参数
    ):
        """
        初始化飞行终端对象。

        输入参数：
        - terminal_id: str
            终端唯一标识。
        - position: dict
            当前终端位置，采用 LLH 结构化字典：
            {
                "coordinate_type": "llh",
                "longitude_deg": float,
                "latitude_deg": float,
                "altitude_m": float,
            }
        - velocity: dict 或 None
            当前终端在固定发射坐标系中的速度，单位为 m/s。
            格式示例：
            {
                "coordinate_type": "launch",
                "vx_m_s": 200.0,
                "vy_m_s": 0.0,
                "vz_m_s": 0.0,
            }
            若为 None，则默认仅保留 coordinate_type 字段。
        - attitude: dict 或 None
            当前终端姿态信息。
            当前简单版本中可仅保存基础姿态字段。
            若为 None，则默认初始化为空字典。
        - launch_azimuth_deg: float
            当前终端发射方位角，单位为度。
            当前先由配置默认值写入，随后由 update_position() 首次读取有效 A 并锁定。
        - launch_point_longitude_deg: float 或 None
            发射点经度，单位为度；格式示例：121.0。
            修改：当前若未显式传入，则暂时由轨迹文件第 0 秒的第 16 列经度初始化。
            该获取方式只是当前阶段的临时方案，后续可能改为配置文件或外部任务参数。
        - launch_point_latitude_deg: float 或 None
            发射点纬度，单位为度；格式示例：31.0。
            当前若未显式传入，则暂时由轨迹文件第 0 秒的 B 字段初始化。
            该获取方式只是当前阶段的临时方案，后续可能改为配置文件或外部任务参数。
        - current_time: 任意对象
            当前终端状态对应的仿真时刻。
            当前版本不限制其具体类型，可由调度层自行统一。
        - serving_satellite_id: str 或 None
            当前服务卫星 ID。
            若为 None，则表示当前尚未接入服务卫星。
        - serving_downlink_tx_beam_id: str 或 None
            当前服务下行发射波束 ID。
            格式示例："LEO_Polar_0_0_TxBeam_0"。
            若为 None，则表示当前尚未分配下行发射波束。
        - serving_uplink_rx_beam_id: str 或 None
            当前服务上行接收波束 ID。
            格式示例："LEO_Polar_0_0_RxBeam_0"。
            若为 None，则表示当前尚未分配上行接收波束。
        - serving_downlink_signaling_tx_beam_id: str 或 None
            当前服务下行信令发射波束 ID。
            格式示例："LEO_Polar_0_0_TxBeam_4"。
            若为 None，则表示当前尚未分配下行信令发射波束。
        - serving_uplink_signaling_rx_beam_id: str 或 None
            当前服务上行信令接收波束 ID。
            格式示例："LEO_Polar_0_0_RxBeam_4"。
            若为 None，则表示当前尚未分配上行信令接收波束。
        - candidate_satellite_ids: list 或 None
            当前候选卫星 ID 列表。
            若为 None，则初始化为空列表。
        - current_elevation_deg: float 或 None
            当前服务卫星仰角，单位为度。
        - current_distance_m: float 或 None
            当前服务距离，单位为米。
        - current_downlink_snr_db: float 或 None
            当前下行信噪比，单位为 dB。
        - current_downlink_eirp_dbw: float 或 None
            当前下行链路 EIRP，单位为 dBW。
            格式示例：40.0
        - current_downlink_g_over_t_db_per_k: float 或 None
            当前下行链路 G/T，单位为 dB/K。
            格式示例：5.38
        - current_downlink_tx_gain_db: float 或 None
            当前下行链路发射天线增益，单位为 dB。
            格式示例：20.0
        - current_downlink_rx_gain_db: float 或 None
            当前下行链路接收天线增益，单位为 dB。
            格式示例：30.0
        - current_downlink_path_loss_db: float 或 None
            当前下行链路路径损耗，单位为 dB。
            格式示例：180.5
        - current_downlink_signaling_snr_db: float 或 None
            当前下行信令链路信噪比，单位为 dB。格式示例：6.72
        - current_downlink_signaling_eirp_dbw: float 或 None
            当前下行信令链路 EIRP，单位为 dBW。格式示例：40.0
        - current_downlink_signaling_g_over_t_db_per_k: float 或 None
            当前下行信令链路 G/T，单位为 dB/K。格式示例：5.38
        - current_downlink_signaling_tx_gain_db: float 或 None
            当前下行信令链路发射天线增益，单位为 dB。格式示例：20.0
        - current_downlink_signaling_rx_gain_db: float 或 None
            当前下行信令链路接收天线增益，单位为 dB。格式示例：30.0
        - current_downlink_signaling_path_loss_db: float 或 None
            当前下行信令链路路径损耗，单位为 dB。格式示例：180.5
        - current_uplink_snr_db: float 或 None
            当前上行信噪比，单位为 dB。格式示例：6.72
        - current_uplink_eirp_dbw: float 或 None
            当前上行链路 EIRP，单位为 dBW。格式示例：34.54
        - current_uplink_g_over_t_db_per_k: float 或 None
            当前上行链路 G/T，单位为 dB/K。格式示例：1.40
        - current_uplink_tx_gain_db: float 或 None
            当前上行链路发射天线增益，单位为 dB。格式示例：30.0
        - current_uplink_rx_gain_db: float 或 None
            当前上行链路接收天线增益，单位为 dB。格式示例：20.0
        - current_uplink_path_loss_db: float 或 None
            当前上行链路路径损耗，单位为 dB。格式示例：185.0
        - current_uplink_signaling_snr_db: float 或 None
            当前上行信令链路信噪比，单位为 dB。格式示例：6.72
        - current_uplink_signaling_eirp_dbw: float 或 None
            当前上行信令链路 EIRP，单位为 dBW。格式示例：34.54
        - current_uplink_signaling_g_over_t_db_per_k: float 或 None
            当前上行信令链路 G/T，单位为 dB/K。格式示例：1.40
        - current_uplink_signaling_tx_gain_db: float 或 None
            当前上行信令链路发射天线增益，单位为 dB。格式示例：30.0
        - current_uplink_signaling_rx_gain_db: float 或 None
            当前上行信令链路接收天线增益，单位为 dB。格式示例：20.0
        - current_uplink_signaling_path_loss_db: float 或 None
            当前上行信令链路路径损耗，单位为 dB。格式示例：185.0
        - bandwidth_demand_map: dict 或 None
            各链路带宽需求配置，记录所需信息速率、指定调制方式和指定编码方式。
            格式示例：
            {
                "service_uplink": {"required_rate_bps": 64000.0, "modulation": "QPSK", "coding": "1/2"},
                "service_downlink": {"required_rate_bps": 128000.0, "modulation": None, "coding": None},
            }
        - bandwidth_allocation_map: dict 或 None
            当前步带宽分配结果，记录已分配带宽、失败原因、选中的调制方式和编码方式。
            格式示例：
            {
                "service_uplink": {
                    "allocated_bandwidth_hz": 0.0,
                    "failure_reason": None,
                    "selected_modulation": "BPSK",
                    "selected_coding": "1/2",
                },
                "service_downlink": {
                    "allocated_bandwidth_hz": None,
                    "failure_reason": "snr_below_threshold",
                    "selected_modulation": None,
                    "selected_coding": None,
                },
            }
        - tx_power_dbw: float
            当前终端发射功率，单位为 dBW。
        - max_eirp_dbw: float 或 None
            终端最大 EIRP，单位为 dBW。格式示例：34.54
        - antenna_set_list: list 或 None
            终端关联的多套天线对象列表。
            数据格式示例：
            [
                {
                    "tx_antenna_model": AntennaModel(...),
                    "rx_antenna_model": AntennaModel(...),
                },
                {
                    "tx_antenna_model": AntennaModel(...),
                    "rx_antenna_model": AntennaModel(...),
                },
                {
                    "tx_antenna_model": AntennaModel(...),
                    "rx_antenna_model": AntennaModel(...),
                },
            ]
        - noise_temperature_k: float
            终端接收噪声温度，单位为 K。
        - is_active: bool
            终端是否处于启用状态。
        - max_g_over_t_db_per_k: float 或 None
            终端最大 G/T，单位 dB/K。
            格式示例：9.92
        - current_downlink_doppler_shift_hz: float 或 None
            当前业务下行链路的有符号多普勒频移，单位 Hz。
            格式示例：-125000.0 或 None。
        - current_downlink_signaling_doppler_shift_hz: float 或 None
            当前信令下行链路的有符号多普勒频移，单位 Hz。
            格式示例：-124500.0 或 None。
        - current_uplink_doppler_shift_hz: float 或 None
            当前业务上行链路的有符号多普勒频移，单位 Hz。
            格式示例：95000.0 或 None。
        - current_uplink_signaling_doppler_shift_hz: float 或 None
            当前信令上行链路的有符号多普勒频移，单位 Hz。
            格式示例：94800.0 或 None。

        输出：
        - 无返回值。

        功能说明：
        - 保存当前简单框架所需的基础属性；
        - 校验位置、速度、姿态、发射方位角、候选卫星列表及链路状态字段的合法性；
        - 保存终端关联的多套天线对象，后续链路计算可遍历这些天线对象选择最大增益；
        - 去掉 mobility_params 属性，使终端对象更贴合“外部轨迹文件驱动”的实现方案。
        """
        if not isinstance(terminal_id, str) or not terminal_id:
            raise ValueError("terminal_id 必须是非空字符串。")

        normalized_position = self._normalize_llh_position(position)
        normalized_velocity = self._normalize_velocity(velocity)
        normalized_attitude = self._normalize_attitude(attitude)
        normalized_serving_satellite_id = self._normalize_optional_id(
            serving_satellite_id,
            "serving_satellite_id",
        )
        normalized_serving_downlink_tx_beam_id = self._normalize_optional_id(
            serving_downlink_tx_beam_id,
            "serving_downlink_tx_beam_id",
        )
        normalized_serving_uplink_rx_beam_id = self._normalize_optional_id(
            serving_uplink_rx_beam_id,
            "serving_uplink_rx_beam_id",
        )
        normalized_serving_downlink_signaling_tx_beam_id = self._normalize_optional_id(
            serving_downlink_signaling_tx_beam_id,
            "serving_downlink_signaling_tx_beam_id",
        )
        normalized_serving_uplink_signaling_rx_beam_id = self._normalize_optional_id(
            serving_uplink_signaling_rx_beam_id,
            "serving_uplink_signaling_rx_beam_id",
        )
        normalized_candidate_satellite_ids = self._normalize_candidate_satellite_ids(
            candidate_satellite_ids
        )

        if bandwidth_demand_map is None:
            bandwidth_demand_map = {
                "service_uplink": {"required_rate_bps": 0.0, "modulation": None, "coding": None},
                "service_downlink": {"required_rate_bps": 0.0, "modulation": None, "coding": None},
                "signaling_uplink": {"required_rate_bps": 0.0, "modulation": None, "coding": None},
                "signaling_downlink": {"required_rate_bps": 0.0, "modulation": None, "coding": None},
            }
        if bandwidth_allocation_map is None:
            bandwidth_allocation_map = {
                "service_uplink": {
                    "allocated_bandwidth_hz": None,
                    "failure_reason": None,
                    "selected_modulation": None,
                    "selected_coding": None,
                    # todo 7_15 修改开始
                    "selected_information_rate_bps": None,
                    "selected_eb_n0_db": None,
                    # todo 7_24 新增：记录选中 MCS 的解调门限。
                    "selected_demodulation_threshold_db": None,
                    # todo 7_15 修改结束
                },
                "service_downlink": {
                    "allocated_bandwidth_hz": None,
                    "failure_reason": None,
                    "selected_modulation": None,
                    "selected_coding": None,
                    # todo 7_15 修改开始
                    "selected_information_rate_bps": None,
                    "selected_eb_n0_db": None,
                    # todo 7_24 新增：记录选中 MCS 的解调门限。
                    "selected_demodulation_threshold_db": None,
                    # todo 7_15 修改结束
                },
                "signaling_uplink": {
                    "allocated_bandwidth_hz": None,
                    "failure_reason": None,
                    "selected_modulation": None,
                    "selected_coding": None,
                    # todo 7_15 修改开始
                    "selected_information_rate_bps": None,
                    "selected_eb_n0_db": None,
                    # todo 7_24 新增：记录选中 MCS 的解调门限。
                    "selected_demodulation_threshold_db": None,
                    # todo 7_15 修改结束
                },
                "signaling_downlink": {
                    "allocated_bandwidth_hz": None,
                    "failure_reason": None,
                    "selected_modulation": None,
                    "selected_coding": None,
                    # todo 7_15 修改开始
                    "selected_information_rate_bps": None,
                    "selected_eb_n0_db": None,
                    # todo 7_24 新增：记录选中 MCS 的解调门限。
                    "selected_demodulation_threshold_db": None,
                    # todo 7_15 修改结束
                },
            }

        # if current_elevation_deg is not None:
        #     self._validate_number(current_elevation_deg, "current_elevation_deg")
        #     current_elevation_deg = float(current_elevation_deg)
        #
        # if current_distance_m is not None:
        #     self._validate_number(current_distance_m, "current_distance_m")
        #     current_distance_m = float(current_distance_m)
        #     if current_distance_m < 0.0:
        #         raise ValueError("current_distance_m 不能为负数。")
        #
        # if current_downlink_snr_db is not None:
        #     self._validate_number(current_downlink_snr_db, "current_downlink_snr_db")
        #     current_downlink_snr_db = float(current_downlink_snr_db)
        #
        # if current_downlink_eirp_dbw is not None:
        #     self._validate_number(current_downlink_eirp_dbw, "current_downlink_eirp_dbw")
        #     current_downlink_eirp_dbw = float(current_downlink_eirp_dbw)
        #
        # if current_downlink_g_over_t_db_per_k is not None:
        #     self._validate_number(
        #         current_downlink_g_over_t_db_per_k,
        #         "current_downlink_g_over_t_db_per_k",
        #     )
        #     current_downlink_g_over_t_db_per_k = float(
        #         current_downlink_g_over_t_db_per_k
        #     )
        #
        # if current_downlink_tx_gain_db is not None:
        #     self._validate_number(
        #         current_downlink_tx_gain_db,
        #         "current_downlink_tx_gain_db",
        #     )
        #     current_downlink_tx_gain_db = float(current_downlink_tx_gain_db)
        #
        # if current_downlink_rx_gain_db is not None:
        #     self._validate_number(
        #         current_downlink_rx_gain_db,
        #         "current_downlink_rx_gain_db",
        #     )
        #     current_downlink_rx_gain_db = float(current_downlink_rx_gain_db)
        #
        # if current_downlink_path_loss_db is not None:
        #     self._validate_number(
        #         current_downlink_path_loss_db,
        #         "current_downlink_path_loss_db",
        #     )
        #     current_downlink_path_loss_db = float(current_downlink_path_loss_db)

        # self._validate_number(tx_power_dbw, "tx_power_dbw")
        # self._validate_number(noise_temperature_k, "noise_temperature_k")
        # self._validate_number(launch_azimuth_deg, "launch_azimuth_deg")

        # if max_g_over_t_db_per_k is not None:
        #     self._validate_number(max_g_over_t_db_per_k, "max_g_over_t_db_per_k")
        #
        # if float(noise_temperature_k) <= 0.0:
        #     raise ValueError("noise_temperature_k 必须为正数。")


        if not isinstance(is_active, bool):
            raise ValueError("is_active 必须是 bool 类型。")

        # ====================
        # 当前简单框架下必须实现的属性
        # ====================

        # 终端唯一标识
        self.terminal_id = terminal_id

        # 当前终端位置，采用 LLH 结构化字典描述
        self.position = normalized_position
        # todo start: 剩余服务时长切换 - 缓存上一时刻位置
        # 作用：保存对象上一时刻位置，用于后续根据当前位置和上一时刻位置估算相对运动。
        self.previous_position = None
        # todo end: 剩余服务时长切换 - 缓存上一时刻位置

        # 当前终端速度，当前版本保留为结构化字典，具体字段格式后续再统一
        self.velocity = normalized_velocity

        # 当前终端姿态信息
        self.attitude = normalized_attitude

        # 当前终端发射方位角，单位为度
        self.launch_azimuth_deg = float(launch_azimuth_deg)
        self._launch_azimuth_from_csv_loaded = False

        # 当前若未从配置显式传入发射点经纬度，则在 update_position() 中暂时从轨迹文件第 0 秒读取；后续该来源可能调整。
        self.launch_point_longitude_deg = (
            None if launch_point_longitude_deg is None else float(launch_point_longitude_deg)
        )
        self.launch_point_latitude_deg = (
            None if launch_point_latitude_deg is None else float(launch_point_latitude_deg)
        )

        # 当前状态对应的仿真时刻
        self.current_time = current_time

        # todo start: 飞行终端轨迹编码兼容 - 每个终端实例首次读取时识别并缓存编码
        self._position_csv_encoding = None
        # todo end: 飞行终端轨迹编码兼容 - 新仿真构造终端时重置缓存

        # 当前服务卫星 ID，若尚未接入则为 None
        self.serving_satellite_id = normalized_serving_satellite_id

        # 当前服务下行发射波束 ID，若尚未分配则为 None
        self.serving_downlink_tx_beam_id = normalized_serving_downlink_tx_beam_id

        # 当前服务上行接收波束 ID，若尚未分配则为 None
        self.serving_uplink_rx_beam_id = normalized_serving_uplink_rx_beam_id

        # 当前服务下行信令发射波束 ID，若尚未分配则为 None
        self.serving_downlink_signaling_tx_beam_id = normalized_serving_downlink_signaling_tx_beam_id

        # 当前服务上行信令接收波束 ID，若尚未分配则为 None
        self.serving_uplink_signaling_rx_beam_id = normalized_serving_uplink_signaling_rx_beam_id

        # 当前候选卫星 ID 列表
        self.candidate_satellite_ids = normalized_candidate_satellite_ids

        # 当前服务卫星仰角，单位为度
        self.current_elevation_deg = current_elevation_deg

        # 当前服务距离，单位为米
        self.current_distance_m = current_distance_m

        # 当前下行信噪比，单位为 dB
        self.current_downlink_snr_db = current_downlink_snr_db

        # 当前下行链路 EIRP，单位为 dBW
        self.current_downlink_eirp_dbw = current_downlink_eirp_dbw

        # 当前下行链路 G/T，单位为 dB/K
        self.current_downlink_g_over_t_db_per_k = current_downlink_g_over_t_db_per_k

        # 当前下行链路发射天线增益，单位为 dB
        self.current_downlink_tx_gain_db = current_downlink_tx_gain_db

        # 当前下行链路接收天线增益，单位为 dB
        self.current_downlink_rx_gain_db = current_downlink_rx_gain_db

        # 当前下行链路路径损耗，单位为 dB
        self.current_downlink_path_loss_db = current_downlink_path_loss_db

        # 当前下行信令链路信噪比，单位为 dB
        self.current_downlink_signaling_snr_db = current_downlink_signaling_snr_db

        # 当前下行信令链路 EIRP，单位为 dBW
        self.current_downlink_signaling_eirp_dbw = current_downlink_signaling_eirp_dbw

        # 当前下行信令链路 G/T，单位为 dB/K
        self.current_downlink_signaling_g_over_t_db_per_k = current_downlink_signaling_g_over_t_db_per_k

        # 当前下行信令链路发射天线增益，单位为 dB
        self.current_downlink_signaling_tx_gain_db = current_downlink_signaling_tx_gain_db

        # 当前下行信令链路接收天线增益，单位为 dB
        self.current_downlink_signaling_rx_gain_db = current_downlink_signaling_rx_gain_db

        # 当前下行信令链路路径损耗，单位为 dB
        self.current_downlink_signaling_path_loss_db = current_downlink_signaling_path_loss_db

        # 当前上行信噪比，单位为 dB
        self.current_uplink_snr_db = current_uplink_snr_db

        # 当前上行链路 EIRP，单位为 dBW
        self.current_uplink_eirp_dbw = current_uplink_eirp_dbw

        # 当前上行链路 G/T，单位为 dB/K
        self.current_uplink_g_over_t_db_per_k = current_uplink_g_over_t_db_per_k

        # 当前上行链路发射天线增益，单位为 dB
        self.current_uplink_tx_gain_db = current_uplink_tx_gain_db

        # 当前上行链路接收天线增益，单位为 dB
        self.current_uplink_rx_gain_db = current_uplink_rx_gain_db

        # 当前上行链路路径损耗，单位为 dB
        self.current_uplink_path_loss_db = current_uplink_path_loss_db

        # 当前上行信令链路信噪比，单位为 dB
        self.current_uplink_signaling_snr_db = current_uplink_signaling_snr_db

        # 当前上行信令链路 EIRP，单位为 dBW
        self.current_uplink_signaling_eirp_dbw = current_uplink_signaling_eirp_dbw

        # 当前上行信令链路 G/T，单位为 dB/K
        self.current_uplink_signaling_g_over_t_db_per_k = current_uplink_signaling_g_over_t_db_per_k

        # 当前上行信令链路发射天线增益，单位为 dB
        self.current_uplink_signaling_tx_gain_db = current_uplink_signaling_tx_gain_db

        # 当前上行信令链路接收天线增益，单位为 dB
        self.current_uplink_signaling_rx_gain_db = current_uplink_signaling_rx_gain_db

        # 当前上行信令链路路径损耗，单位为 dB
        self.current_uplink_signaling_path_loss_db = current_uplink_signaling_path_loss_db

        # todo start: 多普勒频移计算 - 阶段3初始化四类链路结果
        self.set_current_downlink_doppler_shift_hz(
            current_downlink_doppler_shift_hz
        )
        self.set_current_downlink_signaling_doppler_shift_hz(
            current_downlink_signaling_doppler_shift_hz
        )
        self.set_current_uplink_doppler_shift_hz(
            current_uplink_doppler_shift_hz
        )
        self.set_current_uplink_signaling_doppler_shift_hz(
            current_uplink_signaling_doppler_shift_hz
        )
        # todo end: 多普勒频移计算 - 阶段3初始化四类链路结果

        # 终端各链路带宽需求，包含所需信息速率和指定调制方式
        self.bandwidth_demand_map = copy.deepcopy(bandwidth_demand_map)

        # 当前仿真步各链路带宽分配结果，包含已分配带宽和失败原因
        self.bandwidth_allocation_map = copy.deepcopy(bandwidth_allocation_map)

        # 当前终端发射功率，单位为 dBW
        self.tx_power_dbw = float(tx_power_dbw)

        # 终端最大 EIRP，单位为 dBW
        self.max_eirp_dbw = None if max_eirp_dbw is None else float(max_eirp_dbw)

        # 终端关联的多套天线对象
        self.antenna_set_list = antenna_set_list

        # 终端接收噪声温度，单位为 K
        self.noise_temperature_k = float(noise_temperature_k)

        # 终端最大 G/T，单位为 dB/K
        self.max_g_over_t_db_per_k = (
            None if max_g_over_t_db_per_k is None
            else float(max_g_over_t_db_per_k)
        )

        # 终端是否处于启用状态
        self.is_active = is_active

        # 终端在某个仿真步内是否发生切换
        self.handover_flag = False

        # 终端状态
        self.state = "IDLE"

        # todo start: 测控站接入切换 - 飞行终端独立状态属性
        # 作用：单独保存飞行终端与测控站之间的服务关系，避免覆盖原有卫星服务关系。
        self.fly_state = "IDLE"
        self.fly_serving_ttc_station_id = None
        self.fly_candidate_ttc_station_ids = []
        self.fly_current_elevation_deg = None
        self.fly_current_distance_m = None
        self.fly_handover_flag = False
        # todo end: 测控站接入切换 - 飞行终端独立状态属性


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
        - 用于检查经度、纬度、高度、仰角、距离、SNR 等数值型字段；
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
        - 统一当前版本飞行终端位置字段的数据格式；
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
            标准化后的发射坐标系速度字典。
            格式示例：
            {
                "coordinate_type": "launch",
                "vx_m_s": 200.0,
                "vy_m_s": 0.0,
                "vz_m_s": 0.0,
            }

        功能说明：
        - 当前版本中要求速度字段为结构化字典；
        - 飞行终端速度坐标系固定为当前项目定义的发射坐标系；
        - 为适配后续轨迹文件格式，当前不强制固定速度字典中的键集合；
        - 若未提供速度，则返回仅含 coordinate_type 的字典。

        实现思路：
        - 深拷贝原始速度字典，避免修改调用方传入的数据；
        - 输入未指定 coordinate_type 时补充 "launch"；
        - 输入指定其他坐标系时立即报告数据错误。
        """
        # todo start: 多普勒频移计算 - 阶段3固定飞行终端速度坐标系标识
        if velocity is None:
            return {"coordinate_type": "launch"}

        if not isinstance(velocity, dict):
            raise ValueError("velocity 必须为 dict 或 None。")

        normalized_velocity = copy.deepcopy(velocity)
        for key in normalized_velocity.keys():
            if not isinstance(key, str) or not key:
                raise ValueError("velocity 中的键必须是非空字符串。")

        coordinate_type = normalized_velocity.get("coordinate_type")
        if coordinate_type is not None and coordinate_type != "launch":
            raise ValueError("飞行终端 velocity['coordinate_type'] 必须为 'launch'。")
        normalized_velocity["coordinate_type"] = "launch"
        # todo end: 多普勒频移计算 - 阶段3固定飞行终端速度坐标系标识

        return normalized_velocity

    def _normalize_attitude(self, attitude):
        """
        校验并规范化飞行终端姿态字段。

        输入参数：
        - attitude: dict 或 None
            原始姿态字段；格式示例：
            {"pitch_deg": 1.0, "yaw_deg": 2.0, "roll_deg": 3.0}

        输出：
        - dict
            标准化后的姿态字典；格式示例：
            {"pitch_deg": 1.0, "yaw_deg": 2.0, "roll_deg": 3.0}

        功能说明：
        - 统一飞行终端姿态字段名称和数值类型；
        - 要求姿态字典包含 pitch_deg、yaw_deg、roll_deg 三个必要字段；
        - 要求三轴姿态角均为有限数，并保留原始有限角度表达；
        - 若初始化时未提供姿态，则使用三轴 0 度姿态保持兼容。

        实现思路：
        - 先处理 None 和类型校验；
        - 再逐项检查必要字段是否存在且可转为有限 float；
        - 最后返回标准字段，避免改变等价旋转所对应的原始姿态角表达。
        """
        if attitude is None:
            attitude = {
                "pitch_deg": 0.0,
                "yaw_deg": 0.0,
                "roll_deg": 0.0,
            }

        if not isinstance(attitude, dict):
            raise ValueError("attitude 必须为 dict 或 None。")

        required_keys = ["pitch_deg", "yaw_deg", "roll_deg"]
        normalized_attitude = {}
        for key in required_keys:
            if key not in attitude:
                raise ValueError("attitude 缺少必要键：{}。".format(key))
            raw_angle_deg = attitude[key]
            if isinstance(raw_angle_deg, bool):
                raise ValueError("attitude['{}'] 必须为有限数。".format(key))
            try:
                angle_deg = float(raw_angle_deg)
            except (TypeError, ValueError, OverflowError) as error:
                raise ValueError("attitude['{}'] 必须为有限数。".format(key)) from error
            if not math.isfinite(angle_deg):
                raise ValueError("attitude['{}'] 必须为有限数。".format(key))
            # 修改：仅校验有限性，保留原始角度以避免截断改变旋转物理意义。
            normalized_attitude[key] = angle_deg

        return normalized_attitude

    def _read_required_csv_float(self, row, field_name, csv_path, target_time_s):
        """
        从 CSV 行中读取必填浮点字段。

        输入参数：
        - row: dict
            按表头映射的当前数据行；格式示例：{"H": "1500", "B": "20.0"}。
            修改：姿态和经度改为按固定列读取，本方法继续读取其他具名字段。
        - field_name: str
            需要读取的字段名；格式示例："B"、"H"、"Vx"。
        - csv_path: pathlib.Path
            当前读取的 CSV 文件路径；格式示例：Path(".../Flying_Terminal_0.csv")。
        - target_time_s: int
            当前仿真秒；格式示例：0、1、2。

        返回值：
        - float
            读取并转换后的字段值；格式示例：12.5。

        功能说明：
        - 为位置、速度等每秒必填字段提供统一读取逻辑；
        - 字段缺失、字段为空或字段不能转为 float 时立即报错。

        实现思路：
        - 先判断字段是否存在；
        - 再判断单元格是否为空；
        - 最后复用 _validate_number 完成数值校验并返回 float。
        """
        if field_name not in row:
            raise ValueError(
                "终端位置文件 {} 第 {} 秒缺少字段 {}。".format(
                    csv_path,
                    target_time_s,
                    field_name,
                )
            )

        value = row[field_name]
        if value is None or str(value).strip() == "":
            raise ValueError(
                "终端位置文件 {} 第 {} 秒字段 {} 为空。".format(
                    csv_path,
                    target_time_s,
                    field_name,
                )
            )

        self._validate_number(value, "{}[{}]".format(field_name, target_time_s))
        return float(value)

    # todo start: 飞行终端固定列读取 - 校验姿态和经度数据
    def _read_required_csv_column_float(
            self, row, column_index, field_name, csv_path, target_time_s):
        """
        输入参数：
        - row: list[str]，CSV 原始数据行；格式示例：["0", "1500", ...]。
        - column_index: int，从 0 开始的列索引；格式示例：11 表示姿态第 12 列，15 表示经度第 16 列。
        - field_name: str，属性名；格式示例："pitch_deg"、"longitude_deg"。
        - csv_path: pathlib.Path，文件路径；格式示例：Path("Flying_Terminal_0.csv")。
        - target_time_s: int，当前仿真秒；格式示例：0、1、2。

        返回值：
        - float，指定列的有限数值，姿态和经度的单位均为度；格式示例：12.5、110.2。

        功能说明：
        - 修改：按列位置读取姿态或经度，不依赖该列的表头文字；
        - 列缺失、值为空或不是有限数时，报告终端、文件、秒数、列号和属性名。

        实现思路：
        - 检查列是否存在和单元格是否为空，再转换为 float 并检查有限性。
        """
        field_context = "终端 {} 位置文件 {} 第 {} 秒第 {} 列（{}）".format(
            self.terminal_id, csv_path, target_time_s, column_index + 1, field_name,
        )
        if column_index >= len(row):
            raise ValueError(field_context + "缺少数据列。")

        value = row[column_index]
        if value is None or str(value).strip() == "":
            raise ValueError(field_context + "为空。")
        try:
            value = float(value)
        except (TypeError, ValueError, OverflowError) as error:
            raise ValueError(field_context + "必须为有限数。") from error
        if not math.isfinite(value):
            raise ValueError(field_context + "必须为有限数。")
        return value
    # todo end: 飞行终端固定列读取 - 校验姿态和经度数据

    def _read_optional_csv_float(self, row, field_name, csv_path, target_time_s):
        """
        从 CSV 行中读取可选浮点字段。

        输入参数：
        - row: dict
            按表头映射的当前数据行；格式示例：{"A": "65.4"} 或 {"A": ""}。
            修改：数据行由 csv.reader 读取后映射，保持原有可选字段读取方式。
        - field_name: str
            需要读取的字段名；格式示例："A"。
        - csv_path: pathlib.Path
            当前读取的 CSV 文件路径；格式示例：Path(".../Flying_Terminal_0.csv")。
        - target_time_s: int
            当前仿真秒；格式示例：0、1、2。

        返回值：
        - float 或 None
            字段有值时返回 float，字段缺失或为空时返回 None；格式示例：65.4 或 None。

        功能说明：
        - 为发射方位角 A 这类允许后续行为空的字段提供统一读取逻辑；
        - 字段存在且非空时必须能转为 float。

        实现思路：
        - 缺失字段和空单元格都视为 None；
        - 非空单元格复用 _validate_number 校验后返回 float。
        """
        if field_name not in row:
            return None

        value = row[field_name]
        if value is None or str(value).strip() == "":
            return None

        self._validate_number(value, "{}[{}]".format(field_name, target_time_s))
        return float(value)

    def _normalize_optional_id(self, value, field_name):
        """
        校验可选 ID 字段。

        输入参数：
        - value: str 或 None
            待校验的 ID 字段值。
        - field_name: str
            字段名称。

        输出：
        - str 或 None
            标准化后的 ID 字段值。

        功能说明：
        - 用于服务卫星 ID、服务波束 ID 等可选字符串字段的校验；
        - 允许以 None 表示“当前未设置”。
        """
        if value is None:
            return None

        if not isinstance(value, str) or not value:
            raise ValueError("{} 必须是非空字符串或 None。".format(field_name))

        return value

    def _normalize_candidate_satellite_ids(self, candidate_satellite_ids):
        """
        校验并规范化候选卫星 ID 列表。

        输入参数：
        - candidate_satellite_ids: list 或 None
            原始候选卫星 ID 列表。

        输出：
        - list
            去重并保持原有顺序后的卫星 ID 列表。

        功能说明：
        - 统一飞行终端对象对候选卫星列表的存储方式；
        - 避免重复卫星 ID 被初始化到列表中。
        """
        if candidate_satellite_ids is None:
            return []

        if not isinstance(candidate_satellite_ids, list):
            raise ValueError("candidate_satellite_ids 必须为 list 或 None。")

        normalized_ids = []
        seen_ids = set()
        for satellite_id in candidate_satellite_ids:
            if not isinstance(satellite_id, str) or not satellite_id:
                raise ValueError(
                    "candidate_satellite_ids 中的元素必须是非空字符串。"
                )
            if satellite_id not in seen_ids:
                normalized_ids.append(satellite_id)
                seen_ids.add(satellite_id)

        return normalized_ids

    # todo start: 飞行终端轨迹编码兼容 - 完整检查文件并缓存成功的编码
    def _get_position_csv_encoding(self, csv_path):
        """
        输入参数：
        - csv_path: pathlib.Path，当前终端的轨迹文件路径；
            格式示例：Path("Output_Files/Position/Flying_Terminal/Flying_Terminal_0.csv")。

        返回值：
        - str，已通过完整文件解码检查的编码；格式示例："utf-8-sig"、"gb18030"。

        功能说明：
        - 支持带或不带 BOM 的 UTF-8，以及可用 GB18030 解码的 GBK/GB2312 文件；
        - 编码保存在当前终端实例中，后续时间步直接复用；轨迹文件在本轮仿真期间应保持不变；
        - 两种编码均失败时抛出含终端和文件信息的 UnicodeError，并保留原始解码异常。

        实现思路：
        - 优先使用缓存，否则依次尝试 utf-8-sig、gb18030；
        - 严格分块解码至文件末尾，仅检查编码，不解析 CSV，也不长期保存文件内容；
        - 仅捕获 UnicodeDecodeError 进行回退，其他文件访问错误直接向上传递；
        - 全文件解码成功后才缓存编码，调用方随后读取数据并更新终端状态。
        """
        if self._position_csv_encoding is not None:
            return self._position_csv_encoding

        last_error = None
        for encoding in ("utf-8-sig", "gb18030"):
            try:
                with csv_path.open("r", encoding=encoding, errors="strict", newline="") as csv_file:
                    while csv_file.read(64 * 1024):
                        pass
            except UnicodeDecodeError as error:
                last_error = error
                continue
            self._position_csv_encoding = encoding
            return encoding

        raise UnicodeError(
            "终端 {} 位置文件 {} 无法使用 utf-8-sig 或 gb18030 完整解码，"
            "请检查文件编码或文件是否损坏。".format(self.terminal_id, csv_path)
        ) from last_error
    # todo end: 飞行终端轨迹编码兼容 - 完整检查文件并缓存成功的编码

    def update_position(
            self,
            time_step_s,
            attitude_deviation_deg=0.0,
            deviation_random_seed=0,
    ):
        """
        按时间步更新飞行终端位置、速度、姿态、发射方位角和发射点经纬度。

        输入参数：
        - time_step_s: float
            当前仿真秒，单位为秒；格式示例：0、1、2。

        - attitude_deviation_deg: float
            姿态随机偏差最大绝对值，单位为度；格式示例：0.0、0.1、0.2。
            pitch / yaw / roll 分别叠加
            [-attitude_deviation_deg, +attitude_deviation_deg] 范围内的随机偏差。

        - deviation_random_seed: int
            姿态随机偏差使用的全局随机种子；格式示例：20260623。

        输出参数：
        - 无。

        返回值：
        - None
            格式示例：None。

        功能说明：
        - 若 launch_point_longitude_deg 或 launch_point_latitude_deg 尚未初始化，则从轨迹文件第 0 秒数据中读取；
        - 修改：当前暂时使用第 0 秒第 16 列经度和 B 字段作为固定发射点经纬度，该来源后续可能改为配置文件或外部任务参数；
        - 从飞行终端位置 CSV 中读取当前秒对应的数据行；
        - 修改：固定读取第 16 列经度，并按列名读取 B、H，更新 LLH 位置；
        - 读取 Vx、Vy、Vz 并更新发射坐标系速度，单位保持为 m/s；
        - 修改：固定读取第 12、13、14 列，叠加姿态随机偏差后分别写入 pitch_deg、yaw_deg、roll_deg；
        - 首次读取有效 A 后锁定发射方位角；后续 A 为空时沿用首次值，
          后续非空 A 与首次值不同时报告数据错误。

        实现思路：
        - 当前 CSV 默认严格按时间顺序排列，第 0 行数据对应第 0 秒；
        - 修改：首次读取前完整检查 UTF-8/GB18030 编码并缓存，后续时间步复用，不重复识别；
        - 先检查发射点经纬度属性是否为空，若为空则读取轨迹文件首行并保存第 16 列经度和 B；
        - 位置、速度和姿态均从当前秒对应的同一行读取并完成规范化；
        - 修改：csv.reader 跳过表头后按列读取姿态和经度，忽略这四列的名称（允许为空）；
        - 姿态和经度数据每秒必填，列缺失、值为空或不是有限数时立即报错；其他字段仍按列名读取；
        - 使用 deviation_random_seed、当前秒和终端 ID 生成一组可复现姿态偏差；
        - 发射方位角 A 是飞行全程定值，允许后续行为空，但第一次读取时必须存在；
        - 后续非空 A 必须与首次读取值相同，并在写入位置和姿态前完成校验。
        """
        target_time_s = int(time_step_s)

        project_root = Path(__file__).resolve().parents[2]
        csv_path = (
                project_root
                / "Output_Files"
                / "Position"
                / "Flying_Terminal"
                # / "Flying_Terminal_Attitude_Baseline"
                / f"{self.terminal_id}.csv"
        )

        if not csv_path.exists():
            raise FileNotFoundError("未找到终端位置文件: {}".format(csv_path))

        # todo start: 飞行终端轨迹编码兼容 - 在发射点及当前状态写入前完成编码检查
        csv_encoding = self._get_position_csv_encoding(csv_path)
        # todo end: 飞行终端轨迹编码兼容 - 首行和当前行使用同一已验证编码

        if self.launch_point_longitude_deg is None or self.launch_point_latitude_deg is None:
            # 修改：首次发射点读取使用缓存编码。
            with csv_path.open("r", encoding=csv_encoding, newline="") as csv_file:
                # todo start: 飞行终端姿态固定列读取 - 保留首行各列，跳过完全空行
                reader = csv.reader(csv_file)
                fieldnames = next(reader, [])
                first_row = next((row for row in reader if row), None)
                # todo end: 飞行终端姿态固定列读取 - 保留首行各列，跳过完全空行

            if first_row is None:
                raise ValueError(
                    "终端位置文件 {} 中没有可用于初始化发射点的第 0 秒数据。".format(csv_path)
                )

            # 当前暂时使用轨迹文件第 0 秒经纬度作为发射点；后续该来源可能改为配置文件或外部任务参数。
            # todo start: 飞行终端经度固定列读取 - 从原始首行第 16 列初始化发射点经度
            if self.launch_point_longitude_deg is None:
                self.launch_point_longitude_deg = self._read_required_csv_column_float(
                    first_row, 15, "launch_point_longitude_deg", csv_path, 0,
                )
            # todo end: 飞行终端经度固定列读取 - 从原始首行第 16 列初始化发射点经度

            # todo start: 飞行终端固定列读取 - 排除姿态和经度表头，避免与其他字段重名
            first_row = {
                name: value
                for index, (name, value) in enumerate(zip(fieldnames, first_row))
                if index not in (11, 12, 13, 15)
            }
            # todo end: 飞行终端固定列读取 - 排除姿态和经度表头，避免与其他字段重名

            if self.launch_point_latitude_deg is None:
                self.launch_point_latitude_deg = self._read_required_csv_float(
                    first_row,
                    "B",
                    csv_path,
                    0,
                )

        selected_row = None

        # 修改：逐秒状态读取使用缓存编码。
        with csv_path.open("r", encoding=csv_encoding, newline="") as csv_file:
            # todo start: 飞行终端姿态固定列读取 - 保留原始列顺序并跳过表头
            reader = csv.reader(csv_file)
            fieldnames = next(reader, [])
            # todo end: 飞行终端姿态固定列读取 - 保留原始列顺序并跳过表头

            # for row in reader:
            #     if int(float(row["Time"])) == target_time_s:
            #         selected_row = row
            #         break

            # 核心修改：使用 enumerate 遍历，不再解析 "Time" 列
            # 假设 CSV 数据是严格按时间顺序排列的，第 0 行数据对应第 0 秒
            # 修改：与原 DictReader 一致，完全空行不占用仿真秒序号。
            for i, row in enumerate(row for row in reader if row):
                if i == target_time_s:
                    selected_row = row
                    break

        # 修改：经度已改为从原始数据行第 16 列读取。
        # latitude_deg = float(selected_row["B"])
        # altitude_km = float(selected_row["H"])
        if selected_row is None:
            raise ValueError(
                "终端位置文件 {} 中未找到第 {} 秒数据。".format(
                    csv_path,
                    target_time_s,
                )
            )

        # todo start: 飞行终端姿态固定列读取 - 第 12/13/14 列对应 pitch/yaw/roll
        pitch_deg = self._read_required_csv_column_float(
            selected_row, 11, "pitch_deg", csv_path, target_time_s,
        )
        yaw_deg = self._read_required_csv_column_float(
            selected_row, 12, "yaw_deg", csv_path, target_time_s,
        )
        roll_deg = self._read_required_csv_column_float(
            selected_row, 13, "roll_deg", csv_path, target_time_s,
        )
        # todo start: 飞行终端经度固定列读取 - 第 16 列对应当前经度
        longitude_deg = self._read_required_csv_column_float(
            selected_row, 15, "longitude_deg", csv_path, target_time_s,
        )
        # todo end: 飞行终端经度固定列读取 - 第 16 列对应当前经度
        # 修改：仅为目标行建立其他字段的映射；姿态和经度原始表头不参与映射。
        selected_row = {
            name: value
            for index, (name, value) in enumerate(zip(fieldnames, selected_row))
            if index not in (11, 12, 13, 15)
        }
        # todo end: 飞行终端姿态固定列读取 - 第 12/13/14 列对应 pitch/yaw/roll

        latitude_deg = self._read_required_csv_float(
            selected_row,
            "B",
            csv_path,
            target_time_s,
        )
        altitude_km = self._read_required_csv_float(
            selected_row,
            "H",
            csv_path,
            target_time_s,
        )
        # todo start: 多普勒频移计算 - 阶段9读取发射坐标系速度
        vx_m_s = self._read_required_csv_float(
            selected_row,
            "Vx",
            csv_path,
            target_time_s,
        )
        vy_m_s = self._read_required_csv_float(
            selected_row,
            "Vy",
            csv_path,
            target_time_s,
        )
        vz_m_s = self._read_required_csv_float(
            selected_row,
            "Vz",
            csv_path,
            target_time_s,
        )
        # todo end: 多普勒频移计算 - 阶段9读取发射坐标系速度

        attitude_deviation = generate_attitude_deviation(
            seed=deviation_random_seed,
            time_s=target_time_s,
            terminal_id=self.terminal_id,
            max_abs_deg=attitude_deviation_deg,
        )
        pitch_deg += attitude_deviation["pitch_deg"]
        yaw_deg += attitude_deviation["yaw_deg"]
        roll_deg += attitude_deviation["roll_deg"]

        launch_azimuth_deg = self._read_optional_csv_float(
            selected_row,
            "A",
            csv_path,
            target_time_s,
        )

        # todo start: 多普勒频移计算 - 阶段3锁定并校验固定发射方位角
        if launch_azimuth_deg is None:
            if not self._launch_azimuth_from_csv_loaded:
                raise ValueError(
                    "终端位置文件 {} 第 {} 秒字段 A 为空，且此前没有有效 A 可沿用。".format(
                        csv_path,
                        target_time_s,
                    )
                )
        elif not self._launch_azimuth_from_csv_loaded:
            self.set_launch_azimuth_deg(launch_azimuth_deg)
            self._launch_azimuth_from_csv_loaded = True
        elif launch_azimuth_deg != self.launch_azimuth_deg:
            raise ValueError(
                "飞行终端 {} 的固定发射方位角 A 不一致：位置文件 {} 第 {} 秒为 {} 度，"
                "首次有效值为 {} 度。".format(
                    self.terminal_id,
                    csv_path,
                    target_time_s,
                    launch_azimuth_deg,
                    self.launch_azimuth_deg,
                )
            )
        # todo end: 多普勒频移计算 - 阶段3锁定并校验固定发射方位角

        # todo start: 多普勒频移计算 - 阶段9规范化当前行的位置、速度和姿态
        updated_position = self._normalize_llh_position(
            {
                "coordinate_type": "llh",
                "longitude_deg": longitude_deg,
                "latitude_deg": latitude_deg,
                "altitude_m": altitude_km,
            }
        )
        updated_velocity = self._normalize_velocity(
            {
                "coordinate_type": "launch",
                "vx_m_s": vx_m_s,
                "vy_m_s": vy_m_s,
                "vz_m_s": vz_m_s,
            }
        )
        updated_attitude = self._normalize_attitude(
            {
                "pitch_deg": pitch_deg,
                "yaw_deg": yaw_deg,
                "roll_deg": roll_deg,
            }
        )
        # todo end: 多普勒频移计算 - 阶段9规范化当前行的位置、速度和姿态

        # todo start: 剩余服务时长切换 - 更新上一时刻位置
        # 作用：在写入新位置前保存旧位置，供剩余服务时长计算使用。
        if self.position is not None:
            self.previous_position = copy.deepcopy(self.position)
        # todo end: 剩余服务时长切换 - 更新上一时刻位置

        # todo start: 多普勒频移计算 - 阶段9同步写入飞行终端状态
        self.position = updated_position
        self.velocity = updated_velocity
        self.attitude = updated_attitude
        self.current_time = target_time_s
        # todo end: 多普勒频移计算 - 阶段9同步写入飞行终端状态

    def get_terminal_id(self):
        """
        返回终端ID。

        输入参数：
        - 无。

        输出：
        - dict
        当前终端位置的 LLH 结构化字典副本。

        功能说明：
        - 为几何计算、接入选择和链路计算模块提供统一的位置读取接口；
        - 返回副本以避免外部代码直接修改内部状态。
        """
        return self.terminal_id

    def get_current_elevation_deg(self):

        return self.current_elevation_deg

    def update_terminal_state(self):

        self.state = "CONNECTED"

    def clear_terminal_state(self):

        self.state = "IDLE"

    def get_position(self):
        """
        返回当前位置。

        输入参数：
        - 无。

        输出：
        - dict
            当前终端位置的 LLH 结构化字典副本。

        功能说明：
        - 为几何计算、接入选择和链路计算模块提供统一的位置读取接口；
        - 返回副本以避免外部代码直接修改内部状态。
        """
        return copy.deepcopy(self.position)

    # todo start: 多普勒频移计算 - 阶段3新增速度坐标标识说明与四类链路结果接口

    def get_velocity(self):
        """
        返回当前发射坐标系速度。

        输入参数：
        - 无。

        返回值：
        - dict
            当前终端速度字典的副本，速度分量单位为 m/s。
            格式示例：
            {
                "coordinate_type": "launch",
                "vx_m_s": 200.0,
                "vy_m_s": 0.0,
                "vz_m_s": 0.0,
            }

        功能说明：
        - 为后续轨迹分析和多普勒频移计算提供统一的速度读取接口；
        - coordinate_type 固定为 "launch"，表示当前项目定义的固定发射坐标系；
        - 返回副本以避免外部代码直接修改内部状态。

        实现思路：
        - 直接返回 self.velocity 的深拷贝。
        """
        return copy.deepcopy(self.velocity)

    def get_current_downlink_doppler_shift_hz(self):
        """
        返回当前业务下行链路的多普勒频移。

        输入参数：
        - 无。

        返回值：
        - float 或 None
            有符号多普勒频移，单位 Hz；未获得有效结果时返回 None。
            格式示例：-125000.0 或 None。

        功能说明：
        - 为场景编排和后续结果使用方提供业务下行多普勒频移读取接口。

        实现思路：
        - 直接返回当前对象保存的业务下行多普勒频移。
        """
        return self.current_downlink_doppler_shift_hz

    def set_current_downlink_doppler_shift_hz(self, doppler_shift_hz):
        """
        写入当前业务下行链路的多普勒频移。

        输入参数：
        - doppler_shift_hz: float 或 None
            有符号多普勒频移，单位 Hz；传入 None 表示清空当前结果。
            格式示例：-125000.0 或 None。

        返回值：
        - None
            无返回值。格式示例：None。

        功能说明：
        - 保存业务下行链路的一阶几何多普勒频移；
        - 支持在链路无效或计算条件不足时清空结果。

        实现思路：
        - None 直接写入；其他输入必须是可转换为 float 的有限数值。
        """
        if doppler_shift_hz is None:
            self.current_downlink_doppler_shift_hz = None
            return
        if isinstance(doppler_shift_hz, bool):
            raise ValueError("doppler_shift_hz 必须为有限数值或 None。")
        self._validate_number(doppler_shift_hz, "doppler_shift_hz")
        normalized_value = float(doppler_shift_hz)
        if not math.isfinite(normalized_value):
            raise ValueError("doppler_shift_hz 必须为有限数值或 None。")
        self.current_downlink_doppler_shift_hz = normalized_value

    def get_current_downlink_signaling_doppler_shift_hz(self):
        """
        返回当前信令下行链路的多普勒频移。

        输入参数：
        - 无。

        返回值：
        - float 或 None
            有符号多普勒频移，单位 Hz；未获得有效结果时返回 None。
            格式示例：-124500.0 或 None。

        功能说明：
        - 为场景编排和后续结果使用方提供信令下行多普勒频移读取接口。

        实现思路：
        - 直接返回当前对象保存的信令下行多普勒频移。
        """
        return self.current_downlink_signaling_doppler_shift_hz

    def set_current_downlink_signaling_doppler_shift_hz(self, doppler_shift_hz):
        """
        写入当前信令下行链路的多普勒频移。

        输入参数：
        - doppler_shift_hz: float 或 None
            有符号多普勒频移，单位 Hz；传入 None 表示清空当前结果。
            格式示例：-124500.0 或 None。

        返回值：
        - None
            无返回值。格式示例：None。

        功能说明：
        - 保存信令下行链路的一阶几何多普勒频移；
        - 支持在链路无效或计算条件不足时清空结果。

        实现思路：
        - None 直接写入；其他输入必须是可转换为 float 的有限数值。
        """
        if doppler_shift_hz is None:
            self.current_downlink_signaling_doppler_shift_hz = None
            return
        if isinstance(doppler_shift_hz, bool):
            raise ValueError("doppler_shift_hz 必须为有限数值或 None。")
        self._validate_number(doppler_shift_hz, "doppler_shift_hz")
        normalized_value = float(doppler_shift_hz)
        if not math.isfinite(normalized_value):
            raise ValueError("doppler_shift_hz 必须为有限数值或 None。")
        self.current_downlink_signaling_doppler_shift_hz = normalized_value

    def get_current_uplink_doppler_shift_hz(self):
        """
        返回当前业务上行链路的多普勒频移。

        输入参数：
        - 无。

        返回值：
        - float 或 None
            有符号多普勒频移，单位 Hz；未获得有效结果时返回 None。
            格式示例：95000.0 或 None。

        功能说明：
        - 为场景编排和后续结果使用方提供业务上行多普勒频移读取接口。

        实现思路：
        - 直接返回当前对象保存的业务上行多普勒频移。
        """
        return self.current_uplink_doppler_shift_hz

    def set_current_uplink_doppler_shift_hz(self, doppler_shift_hz):
        """
        写入当前业务上行链路的多普勒频移。

        输入参数：
        - doppler_shift_hz: float 或 None
            有符号多普勒频移，单位 Hz；传入 None 表示清空当前结果。
            格式示例：95000.0 或 None。

        返回值：
        - None
            无返回值。格式示例：None。

        功能说明：
        - 保存业务上行链路的一阶几何多普勒频移；
        - 支持在链路无效或计算条件不足时清空结果。

        实现思路：
        - None 直接写入；其他输入必须是可转换为 float 的有限数值。
        """
        if doppler_shift_hz is None:
            self.current_uplink_doppler_shift_hz = None
            return
        if isinstance(doppler_shift_hz, bool):
            raise ValueError("doppler_shift_hz 必须为有限数值或 None。")
        self._validate_number(doppler_shift_hz, "doppler_shift_hz")
        normalized_value = float(doppler_shift_hz)
        if not math.isfinite(normalized_value):
            raise ValueError("doppler_shift_hz 必须为有限数值或 None。")
        self.current_uplink_doppler_shift_hz = normalized_value

    def get_current_uplink_signaling_doppler_shift_hz(self):
        """
        返回当前信令上行链路的多普勒频移。

        输入参数：
        - 无。

        返回值：
        - float 或 None
            有符号多普勒频移，单位 Hz；未获得有效结果时返回 None。
            格式示例：94800.0 或 None。

        功能说明：
        - 为场景编排和后续结果使用方提供信令上行多普勒频移读取接口。

        实现思路：
        - 直接返回当前对象保存的信令上行多普勒频移。
        """
        return self.current_uplink_signaling_doppler_shift_hz

    def set_current_uplink_signaling_doppler_shift_hz(self, doppler_shift_hz):
        """
        写入当前信令上行链路的多普勒频移。

        输入参数：
        - doppler_shift_hz: float 或 None
            有符号多普勒频移，单位 Hz；传入 None 表示清空当前结果。
            格式示例：94800.0 或 None。

        返回值：
        - None
            无返回值。格式示例：None。

        功能说明：
        - 保存信令上行链路的一阶几何多普勒频移；
        - 支持在链路无效或计算条件不足时清空结果。

        实现思路：
        - None 直接写入；其他输入必须是可转换为 float 的有限数值。
        """
        if doppler_shift_hz is None:
            self.current_uplink_signaling_doppler_shift_hz = None
            return
        if isinstance(doppler_shift_hz, bool):
            raise ValueError("doppler_shift_hz 必须为有限数值或 None。")
        self._validate_number(doppler_shift_hz, "doppler_shift_hz")
        normalized_value = float(doppler_shift_hz)
        if not math.isfinite(normalized_value):
            raise ValueError("doppler_shift_hz 必须为有限数值或 None。")
        self.current_uplink_signaling_doppler_shift_hz = normalized_value

    # todo end: 多普勒频移计算 - 阶段3新增速度坐标标识说明与四类链路结果接口

    def get_attitude(self):
        """
        返回当前姿态。

        输入参数：
        - 无。

        输出：
        - dict
            当前终端姿态字典的副本。

        功能说明：
        - 为后续姿态相关几何计算、天线指向和平台状态分析提供统一接口；
        - 返回副本以避免外部代码直接修改内部状态。
        """
        return copy.deepcopy(self.attitude)

    def get_launch_azimuth_deg(self):
        """
        返回当前终端发射方位角。

        输入参数：
        - 无。

        输出：
        - float
            当前终端发射方位角，单位为度。
        """
        return self.launch_azimuth_deg

    def get_launch_point_longitude_deg(self):
        """
        返回飞行终端发射点经度。

        输入参数：
        - 无。

        返回值：
        - float 或 None
            发射点经度，单位为度；格式示例：121.0。
            若终端尚未完成轨迹文件读取且配置中也未传入发射点经度，则可能为 None。

        功能说明：
        - 为终端侧天线增益计算提供固定发射坐标系所需的发射点经度；
        - 修改：当前发射点经度暂时由轨迹文件第 0 秒的第 16 列初始化，后续来源可能改为配置文件或外部任务参数。

        实现思路：
        - 直接返回对象中保存的 launch_point_longitude_deg 属性。
        """
        return self.launch_point_longitude_deg

    def get_launch_point_latitude_deg(self):
        """
        返回飞行终端发射点纬度。

        输入参数：
        - 无。

        返回值：
        - float 或 None
            发射点纬度，单位为度；格式示例：31.0。
            若终端尚未完成轨迹文件读取且配置中也未传入发射点纬度，则可能为 None。

        功能说明：
        - 为终端侧天线增益计算提供固定发射坐标系所需的发射点纬度；
        - 当前发射点纬度暂时由轨迹文件第 0 秒 B 字段初始化，后续来源可能改为配置文件或外部任务参数。

        实现思路：
        - 直接返回对象中保存的 launch_point_latitude_deg 属性。
        """
        return self.launch_point_latitude_deg


    def set_launch_azimuth_deg(self, launch_azimuth_deg):
        """
        写入当前终端发射方位角。

        输入参数：
        - launch_azimuth_deg: float
            当前终端发射方位角，单位为度；格式示例：65.4。

        返回值：
        - None

        功能说明：
        - 更新飞行终端发射坐标系在当地水平面内的方位基准；
        - 该角度定义为正北 0 度、顺时针为正。

        实现思路：
        - 先校验输入值可转为 float；
        - 再将其保存到 launch_azimuth_deg 属性中。
        """
        # self._validate_number(launch_azimuth_deg, "launch_azimuth_deg")
        self.launch_azimuth_deg = float(launch_azimuth_deg)

    def set_serving_satellite(self, satellite_id):
        """
        设置当前服务卫星 ID。

        输入参数：
        - satellite_id: str 或 None
            服务卫星唯一标识。
            当传入 None 时，表示清空当前服务卫星关联。

        输出：
        - 无返回值。

        功能说明：
        - 用于在接入建立、切换完成或断链时更新终端当前关联的服务卫星；
        - 允许传入 None，以支持“未接入”状态。
        """
        self.serving_satellite_id = self._normalize_optional_id(
            satellite_id,
            "satellite_id",
        )


    def set_serving_downlink_tx_beam_id(self, tx_beam_id):
        """
        设置当前服务下行发射波束 ID。

        输入参数：
        - tx_beam_id: str 或 None
            下行发射波束 ID。
            格式示例："LEO_Polar_0_0_TxBeam_0"。
            当传入 None 时，表示清空当前服务下行发射波束关联。

        输出：
        - 无返回值。

        功能说明：
        - 用于在波束分配、切换完成或波束释放时更新终端当前服务下行发射波束；
        - 当前字段只记录 ID，真正的波束对象仍由卫星侧 tx_beam_id_map 维护。

        实现思路：
        - 使用可选 ID 字段的统一处理逻辑；
        - 将处理后的 ID 直接写入 serving_downlink_tx_beam_id。
        """
        self.serving_downlink_tx_beam_id = self._normalize_optional_id(
            tx_beam_id,
            "tx_beam_id",
        )

    def set_serving_uplink_rx_beam_id(self, rx_beam_id):
        """
        设置当前服务上行接收波束 ID。

        输入参数：
        - rx_beam_id: str 或 None
            上行接收波束 ID。
            格式示例："LEO_Polar_0_0_RxBeam_0"。
            当传入 None 时，表示清空当前服务上行接收波束关联。

        输出：
        - 无返回值。

        功能说明：
        - 用于在波束分配、切换完成或波束释放时更新终端当前服务上行接收波束；
        - 当前字段只记录 ID，真正的波束对象仍由卫星侧 rx_beam_id_map 维护。

        实现思路：
        - 使用可选 ID 字段的统一处理逻辑；
        - 将处理后的 ID 直接写入 serving_uplink_rx_beam_id。
        """
        self.serving_uplink_rx_beam_id = self._normalize_optional_id(
            rx_beam_id,
            "rx_beam_id",
        )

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

        功能和实现思路：
        - 仅记录终端当前连接的下行信令发射波束 ID；
        - 真正的波束对象仍由卫星侧 tx_beam_id_map 维护；
        - 复用可选 ID 字段处理逻辑后写入对象属性。
        """
        self.serving_downlink_signaling_tx_beam_id = self._normalize_optional_id(
            tx_beam_id,
            "tx_beam_id",
        )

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

        功能和实现思路：
        - 仅记录终端当前连接的上行信令接收波束 ID；
        - 真正的波束对象仍由卫星侧 rx_beam_id_map 维护；
        - 复用可选 ID 字段处理逻辑后写入对象属性。
        """
        self.serving_uplink_signaling_rx_beam_id = self._normalize_optional_id(
            rx_beam_id,
            "rx_beam_id",
        )

    def get_serving_satellite_id(self):
        """
        返回服务卫星 ID。

        输入参数：
        - 无。

        输出：
        - str 或 None
            当前服务卫星 ID；若尚未接入，则返回 None。

        功能说明：
        - 为接入控制、切换判断和状态查询提供统一的服务卫星读取接口。
        """
        return self.serving_satellite_id


    def get_serving_downlink_tx_beam_id(self):
        """
        返回当前服务下行发射波束 ID。

        输入参数：
        - 无。

        输出：
        - str 或 None
            当前服务下行发射波束 ID；若尚未分配，则返回 None。
            格式示例："LEO_Polar_0_0_TxBeam_0"。

        功能说明：
        - 为下行波束资源释放、覆盖中心指向调整和下行 SNR 计算提供统一读取接口。

        实现思路：
        - 直接返回对象中保存的 serving_downlink_tx_beam_id。
        """
        return self.serving_downlink_tx_beam_id

    def get_serving_uplink_rx_beam_id(self):
        """
        返回当前服务上行接收波束 ID。

        输入参数：
        - 无。

        输出：
        - str 或 None
            当前服务上行接收波束 ID；若尚未分配，则返回 None。
            格式示例："LEO_Polar_0_0_RxBeam_0"。

        功能说明：
        - 为上行波束资源释放、覆盖中心指向调整和后续上行 SNR 计算提供统一读取接口。

        实现思路：
        - 直接返回对象中保存的 serving_uplink_rx_beam_id。
        """
        return self.serving_uplink_rx_beam_id

    def get_serving_downlink_signaling_tx_beam_id(self):
        """
        返回当前服务下行信令发射波束 ID。

        输入参数：
        - 无。

        返回值：
        - str 或 None
            当前服务下行信令发射波束 ID；若尚未分配，则返回 None。
            格式示例："LEO_Polar_0_0_TxBeam_4"。

        功能和实现思路：
        - 为后续信令波束释放、覆盖中心刷新和信令下行 SNR 计算提供统一读取接口；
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

        功能和实现思路：
        - 为后续信令波束释放、覆盖中心刷新和信令上行 SNR 计算提供统一读取接口；
        - 直接返回对象中保存的 serving_uplink_signaling_rx_beam_id。
        """
        return self.serving_uplink_signaling_rx_beam_id

    def get_required_rate_bps(self, link_type):
        """
        返回指定链路的终端所需信息速率。

        输入参数：
        - link_type: str
            链路类型。格式示例："service_uplink"。

        返回值：
        - float
            所需信息速率，单位 bps。格式示例：64000.0。

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_demand_map；
        - 返回该链路 "required_rate_bps" 字段的取值。
        """
        return self.bandwidth_demand_map[link_type]["required_rate_bps"]

    def set_required_rate_bps(self, link_type, required_rate_bps):
        """
        写入指定链路的终端所需信息速率。

        输入参数：
        - link_type: str
            链路类型。格式示例："service_downlink"。
        - required_rate_bps: float
            所需信息速率，单位 bps。格式示例：128000.0。

        返回值：
        - None

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_demand_map；
        - 将 required_rate_bps 写入该链路的 "required_rate_bps" 字段。
        """
        self.bandwidth_demand_map[link_type]["required_rate_bps"] = required_rate_bps

    def get_modulation(self, link_type):
        """
        返回指定链路的终端指定调制方式。

        输入参数：
        - link_type: str
            链路类型。格式示例："signaling_uplink"。

        返回值：
        - str 或 None
            指定调制方式。格式示例："QPSK" 或 None。

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_demand_map；
        - 返回该链路 "modulation" 字段的取值。
        """
        return self.bandwidth_demand_map[link_type]["modulation"]

    def set_modulation(self, link_type, modulation):
        """
        写入指定链路的终端指定调制方式。

        输入参数：
        - link_type: str
            链路类型。格式示例："signaling_downlink"。
        - modulation: str 或 None
            指定调制方式。格式示例："BPSK" 或 None。

        返回值：
        - None

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_demand_map；
        - 将 modulation 写入该链路的 "modulation" 字段。
        """
        self.bandwidth_demand_map[link_type]["modulation"] = modulation

    def get_coding(self, link_type):
        """
        返回指定链路的终端指定编码方式。

        输入参数：
        - link_type: str
            链路类型。格式示例："signaling_uplink"。

        返回值：
        - str 或 None
            指定编码方式。格式示例："1/2" 或 None。

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_demand_map；
        - 返回该链路 "coding" 字段的取值。
        """
        return self.bandwidth_demand_map[link_type]["coding"]

    def set_coding(self, link_type, coding):
        """
        写入指定链路的终端指定编码方式。

        输入参数：
        - link_type: str
            链路类型。格式示例："signaling_downlink"。
        - coding: str 或 None
            指定编码方式。格式示例："3/4" 或 None。

        返回值：
        - None

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_demand_map；
        - 将 coding 写入该链路的 "coding" 字段。
        """
        self.bandwidth_demand_map[link_type]["coding"] = coding

    def get_allocated_bandwidth_hz(self, link_type):
        """
        返回指定链路当前步已分配带宽。

        输入参数：
        - link_type: str
            链路类型。格式示例："service_uplink"。

        返回值：
        - float 或 None
            已分配带宽，单位 Hz。格式示例：0.0、125000.0 或 None。

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_allocation_map；
        - 返回该链路 "allocated_bandwidth_hz" 字段的取值。
        """
        return self.bandwidth_allocation_map[link_type]["allocated_bandwidth_hz"]

    def set_allocated_bandwidth_hz(self, link_type, allocated_bandwidth_hz):
        """
        写入指定链路当前步已分配带宽。

        输入参数：
        - link_type: str
            链路类型。格式示例："service_downlink"。
        - allocated_bandwidth_hz: float 或 None
            已分配带宽，单位 Hz。格式示例：0.0、125000.0 或 None。

        返回值：
        - None

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_allocation_map；
        - 将 allocated_bandwidth_hz 写入该链路的 "allocated_bandwidth_hz" 字段。
        """
        self.bandwidth_allocation_map[link_type]["allocated_bandwidth_hz"] = allocated_bandwidth_hz

    def get_selected_modulation(self, link_type):
        """
        返回指定链路当前步带宽分配选中的调制方式。

        输入参数：
        - link_type: str
            链路类型。格式示例："service_uplink"。

        返回值：
        - str 或 None
            选中的调制方式。格式示例："QPSK" 或 None。

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_allocation_map；
        - 返回该链路 "selected_modulation" 字段的取值。
        """
        return self.bandwidth_allocation_map[link_type]["selected_modulation"]

    def set_selected_modulation(self, link_type, selected_modulation):
        """
        写入指定链路当前步带宽分配选中的调制方式。

        输入参数：
        - link_type: str
            链路类型。格式示例："service_downlink"。
        - selected_modulation: str 或 None
            选中的调制方式。格式示例："BPSK" 或 None。

        返回值：
        - None

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_allocation_map；
        - 将 selected_modulation 写入该链路的 "selected_modulation" 字段。
        """
        self.bandwidth_allocation_map[link_type]["selected_modulation"] = selected_modulation

    def get_selected_coding(self, link_type):
        """
        返回指定链路当前步带宽分配选中的编码方式。

        输入参数：
        - link_type: str
            链路类型。格式示例："signaling_uplink"。

        返回值：
        - str 或 None
            选中的编码方式。格式示例："2/3 LDPC" 或 None。

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_allocation_map；
        - 返回该链路 "selected_coding" 字段的取值。
        """
        return self.bandwidth_allocation_map[link_type]["selected_coding"]

    def set_selected_coding(self, link_type, selected_coding):
        """
        写入指定链路当前步带宽分配选中的编码方式。

        输入参数：
        - link_type: str
            链路类型。格式示例："signaling_downlink"。
        - selected_coding: str 或 None
            选中的编码方式。格式示例："1/2" 或 None。

        返回值：
        - None

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_allocation_map；
        - 将 selected_coding 写入该链路的 "selected_coding" 字段。
        """
        self.bandwidth_allocation_map[link_type]["selected_coding"] = selected_coding

    # todo 7_15 修改开始
    def get_selected_information_rate_bps(self, link_type):
        """
        返回指定链路当前步带宽分配选中的信息速率。

        输入参数：
        - link_type: str
            链路类型。格式示例："service_downlink"。

        返回值：
        - float 或 None
            选中 MCS 的信息速率，单位 bps。格式示例：64000.0 或 None。

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_allocation_map；
        - 返回该链路 "selected_information_rate_bps" 字段的取值。
        """
        return self.bandwidth_allocation_map[link_type]["selected_information_rate_bps"]

    def set_selected_information_rate_bps(self, link_type, selected_information_rate_bps):
        """
        写入指定链路当前步带宽分配选中的信息速率。

        输入参数：
        - link_type: str
            链路类型。格式示例："service_downlink"。
        - selected_information_rate_bps: float 或 None
            选中 MCS 的信息速率，单位 bps。格式示例：64000.0 或 None。

        返回值：
        - None

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_allocation_map；
        - 将 selected_information_rate_bps 写入对应字段。
        """
        self.bandwidth_allocation_map[link_type]["selected_information_rate_bps"] = (
            selected_information_rate_bps
        )

    def get_selected_eb_n0_db(self, link_type):
        """
        返回指定链路当前步带宽分配选中的 Eb/N0。

        输入参数：
        - link_type: str
            链路类型。格式示例："signaling_uplink"。

        返回值：
        - float 或 None
            选中 MCS 对应的 Eb/N0，单位 dB。格式示例：8.5 或 None。

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_allocation_map；
        - 返回该链路 "selected_eb_n0_db" 字段的取值。
        """
        return self.bandwidth_allocation_map[link_type]["selected_eb_n0_db"]

    def set_selected_eb_n0_db(self, link_type, selected_eb_n0_db):
        """
        写入指定链路当前步带宽分配选中的 Eb/N0。

        输入参数：
        - link_type: str
            链路类型。格式示例："signaling_uplink"。
        - selected_eb_n0_db: float 或 None
            选中 MCS 对应的 Eb/N0，单位 dB。格式示例：8.5 或 None。

        返回值：
        - None

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_allocation_map；
        - 将 selected_eb_n0_db 写入对应字段。
        """
        self.bandwidth_allocation_map[link_type]["selected_eb_n0_db"] = selected_eb_n0_db

    # todo 7_24 新增解调门限记录开始
    def get_selected_demodulation_threshold_db(self, link_type):
        """
        返回指定链路当前步带宽分配选中 MCS 的解调门限。

        输入参数：
        - link_type: str
            链路类型。格式示例："signaling_uplink"。

        返回值：
        - float 或 None
            选中 MCS 的解调门限，单位 dB。格式示例：3.0 或 None。

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_allocation_map；
        - 返回该链路 "selected_demodulation_threshold_db" 字段的取值。
        """
        return self.bandwidth_allocation_map[link_type][
            "selected_demodulation_threshold_db"
        ]

    def set_selected_demodulation_threshold_db(
        self,
        link_type,
        selected_demodulation_threshold_db,
    ):
        """
        写入指定链路当前步带宽分配选中 MCS 的解调门限。

        输入参数：
        - link_type: str
            链路类型。格式示例："signaling_uplink"。
        - selected_demodulation_threshold_db: float 或 None
            选中 MCS 的解调门限，单位 dB。格式示例：3.0 或 None。

        返回值：
        - None

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_allocation_map；
        - 将 selected_demodulation_threshold_db 写入对应字段。
        """
        self.bandwidth_allocation_map[link_type][
            "selected_demodulation_threshold_db"
        ] = selected_demodulation_threshold_db
    # todo 7_24 新增解调门限记录结束
    # todo 7_15 修改结束

    def get_bandwidth_allocation_failure_reason(self, link_type):
        """
        返回指定链路当前步带宽分配失败原因。

        输入参数：
        - link_type: str
            链路类型。格式示例："signaling_uplink"。

        返回值：
        - str 或 None
            分配失败原因。格式示例："insufficient_beam_bandwidth" 或 None。

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_allocation_map；
        - 返回该链路 "failure_reason" 字段的取值。
        """
        return self.bandwidth_allocation_map[link_type]["failure_reason"]

    def set_bandwidth_allocation_failure_reason(self, link_type, failure_reason):
        """
        写入指定链路当前步带宽分配失败原因。

        输入参数：
        - link_type: str
            链路类型。格式示例："signaling_downlink"。
        - failure_reason: str 或 None
            分配失败原因。格式示例："snr_below_threshold" 或 None。

        返回值：
        - None

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_allocation_map；
        - 将 failure_reason 写入该链路的 "failure_reason" 字段。
        """
        self.bandwidth_allocation_map[link_type]["failure_reason"] = failure_reason

    def set_handover_flag(self, handover_flag):
        """
        设置当前时间步的切换标志。

        输入参数：
        - handover_flag: bool
            True 表示当前时间步内发生了切换；
            False 表示当前时间步内未发生切换。

        输出：
        - 无返回值。
        """
        if not isinstance(handover_flag, bool):
            raise TypeError("handover_flag must be bool.")
        self.handover_flag = handover_flag

    def get_handover_flag(self):
        """
        返回当前时间步的切换标志。

        输入参数：
        - 无。

        输出：
        - bool
            当前时间步切换标志。
        """
        return self.handover_flag

    def set_current_elevation_deg(self, elevation_deg):
        """
        写入当前服务卫星仰角。

        输入参数：
        - elevation_deg: float 或 None
            当前服务卫星仰角，单位为度。
            当传入 None 时，表示清空当前仰角记录。

        输出：
        - 无返回值。

        功能说明：
        - 用于在几何计算后写入当前服务卫星仰角；
        - 允许传入 None，以支持状态清空。
        """
        if elevation_deg is None:
            self.current_elevation_deg = None
            return

        self._validate_number(elevation_deg, "elevation_deg")
        self.current_elevation_deg = float(elevation_deg)

    def set_current_distance_m(self, distance_m):
        """
        写入当前服务距离。

        输入参数：
        - distance_m: float 或 None
            当前服务距离，单位为米。
            当传入 None 时，表示清空当前距离记录。

        输出：
        - 无返回值。

        功能说明：
        - 用于在距离计算后写入当前服务距离；
        - 允许传入 None，以支持状态清空。
        """
        if distance_m is None:
            self.current_distance_m = None
            return

        self._validate_number(distance_m, "distance_m")
        distance_m = float(distance_m)
        if distance_m < 0.0:
            raise ValueError("distance_m 不能为负数。")

        self.current_distance_m = distance_m

    def clear_candidate_satellite_list(self):
        """
        清空候选卫星列表

        输出：
        - 无返回值。
        """
        self.candidate_satellite_list.clear()


    def set_current_downlink_snr_db(self, snr_db):
        """
        写入下行 SNR。

        输入参数：
        - snr_db: float 或 None
            当前下行信噪比，单位为 dB。
            当传入 None 时，表示清空当前下行 SNR 记录。

        输出：
        - 无返回值。

        功能说明：
        - 用于在链路预算或信道计算后写入当前下行 SNR；
        - 允许传入 None，以支持状态清空。
        """
        if snr_db is None:
            self.current_downlink_snr_db = None
            return

        self._validate_number(snr_db, "snr_db")
        self.current_downlink_snr_db = float(snr_db)

    def set_current_downlink_eirp_dbw(self, eirp_dbw):
        """
        写入当前下行链路 EIRP。

        输入参数：
        - eirp_dbw: float 或 None
            当前下行链路 EIRP，单位为 dBW。
            数据格式示例：40.0 或 None。

        返回值：
        - None

        功能说明：
        - 用于记录 EIRP + G/T 版下行 SNR 计算过程中的 EIRP；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        if eirp_dbw is None:
            self.current_downlink_eirp_dbw = None
            return

        self._validate_number(eirp_dbw, "eirp_dbw")
        self.current_downlink_eirp_dbw = float(eirp_dbw)

    def set_current_downlink_g_over_t_db_per_k(self, g_over_t_db_per_k):
        """
        写入当前下行链路 G/T。

        输入参数：
        - g_over_t_db_per_k: float 或 None
            当前下行链路 G/T，单位为 dB/K。
            数据格式示例：5.38 或 None。

        返回值：
        - None

        功能说明：
        - 用于记录 EIRP + G/T 版下行 SNR 计算过程中的 G/T；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        if g_over_t_db_per_k is None:
            self.current_downlink_g_over_t_db_per_k = None
            return

        self._validate_number(g_over_t_db_per_k, "g_over_t_db_per_k")
        self.current_downlink_g_over_t_db_per_k = float(g_over_t_db_per_k)

    def set_current_downlink_tx_gain_db(self, tx_gain_db):
        """
        写入当前下行链路发射天线增益。

        输入参数：
        - tx_gain_db: float 或 None
            当前下行链路发射天线增益，单位为 dB。
            数据格式示例：20.0 或 None。

        返回值：
        - None

        功能说明：
        - 用于记录 EIRP + G/T 版下行 SNR 计算过程中的 Tx Gain；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        if tx_gain_db is None:
            self.current_downlink_tx_gain_db = None
            return

        self._validate_number(tx_gain_db, "tx_gain_db")
        self.current_downlink_tx_gain_db = float(tx_gain_db)

    def set_current_downlink_rx_gain_db(self, rx_gain_db):
        """
        写入当前下行链路接收天线增益。

        输入参数：
        - rx_gain_db: float 或 None
            当前下行链路接收天线增益，单位为 dB。
            数据格式示例：30.0 或 None。

        返回值：
        - None

        功能说明：
        - 用于记录 EIRP + G/T 版下行 SNR 计算过程中的 Rx Gain；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        if rx_gain_db is None:
            self.current_downlink_rx_gain_db = None
            return

        self._validate_number(rx_gain_db, "rx_gain_db")
        self.current_downlink_rx_gain_db = float(rx_gain_db)

    def set_current_downlink_path_loss_db(self, path_loss_db):
        """
        写入当前下行链路路径损耗。

        输入参数：
        - path_loss_db: float 或 None
            当前下行链路路径损耗，单位为 dB。
            数据格式示例：180.5 或 None。

        返回值：
        - None

        功能说明：
        - 用于记录 EIRP + G/T 版下行 SNR 计算过程中的 Path Loss；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        if path_loss_db is None:
            self.current_downlink_path_loss_db = None
            return

        self._validate_number(path_loss_db, "path_loss_db")
        self.current_downlink_path_loss_db = float(path_loss_db)

    def set_current_downlink_signaling_snr_db(self, snr_db):
        """
        写入下行信令链路 SNR。

        输入参数：
        - snr_db: float 或 None
            当前下行信令链路信噪比，单位为 dB。
            格式示例：6.72 或 None。

        返回值：
        - None

        功能和实现思路：
        - 保存下行信令链路预算得到的 SNR；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        self.current_downlink_signaling_snr_db = None if snr_db is None else float(snr_db)

    def set_current_downlink_signaling_eirp_dbw(self, eirp_dbw):
        """
        写入当前下行信令链路 EIRP。

        输入参数：
        - eirp_dbw: float 或 None
            当前下行信令链路 EIRP，单位为 dBW。
            格式示例：40.0 或 None。

        返回值：
        - None

        功能和实现思路：
        - 保存信令发射波束在当前方向上的实际 EIRP；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        self.current_downlink_signaling_eirp_dbw = None if eirp_dbw is None else float(eirp_dbw)

    def set_current_downlink_signaling_g_over_t_db_per_k(self, g_over_t_db_per_k):
        """
        写入当前下行信令链路 G/T。

        输入参数：
        - g_over_t_db_per_k: float 或 None
            当前下行信令链路接收端 G/T，单位为 dB/K。
            格式示例：5.38 或 None。

        返回值：
        - None

        功能和实现思路：
        - 保存终端接收信令链路时的实际 G/T；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        self.current_downlink_signaling_g_over_t_db_per_k = (
            None if g_over_t_db_per_k is None else float(g_over_t_db_per_k)
        )

    def set_current_downlink_signaling_tx_gain_db(self, tx_gain_db):
        """
        写入当前下行信令链路发射天线增益。

        输入参数：
        - tx_gain_db: float 或 None
            当前下行信令链路发射天线增益，单位为 dB。
            格式示例：20.0 或 None。

        返回值：
        - None

        功能和实现思路：
        - 保存卫星信令发射波束在当前方向上的发射增益；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        self.current_downlink_signaling_tx_gain_db = None if tx_gain_db is None else float(tx_gain_db)

    def set_current_downlink_signaling_rx_gain_db(self, rx_gain_db):
        """
        写入当前下行信令链路接收天线增益。

        输入参数：
        - rx_gain_db: float 或 None
            当前下行信令链路终端接收天线增益，单位为 dB。
            格式示例：30.0 或 None。

        返回值：
        - None

        功能和实现思路：
        - 保存终端接收信令链路时的接收增益；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        self.current_downlink_signaling_rx_gain_db = None if rx_gain_db is None else float(rx_gain_db)

    def set_current_downlink_signaling_path_loss_db(self, path_loss_db):
        """
        写入当前下行信令链路路径损耗。

        输入参数：
        - path_loss_db: float 或 None
            当前下行信令链路路径损耗，单位为 dB。
            格式示例：180.5 或 None。

        返回值：
        - None

        功能和实现思路：
        - 保存使用下行信令频率计算得到的路径损耗；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        self.current_downlink_signaling_path_loss_db = None if path_loss_db is None else float(path_loss_db)

    def set_current_uplink_snr_db(self, snr_db):
        """
        写入上行 SNR。

        输入参数：
        - snr_db: float 或 None
            当前上行信噪比，单位为 dB。格式示例：6.72 或 None。

        返回值：
        - None

        功能和实现思路：
        - 保存上行链路预算得到的 SNR；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        self.current_uplink_snr_db = None if snr_db is None else float(snr_db)

    def set_current_uplink_eirp_dbw(self, eirp_dbw):
        """
        写入当前上行链路 EIRP。

        输入参数：
        - eirp_dbw: float 或 None
            当前上行链路 EIRP，单位为 dBW。格式示例：34.54 或 None。

        返回值：
        - None

        功能和实现思路：
        - 保存终端在当前发射方向上的实际 EIRP；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        self.current_uplink_eirp_dbw = None if eirp_dbw is None else float(eirp_dbw)

    def set_current_uplink_g_over_t_db_per_k(self, g_over_t_db_per_k):
        """
        写入当前上行链路 G/T。

        输入参数：
        - g_over_t_db_per_k: float 或 None
            当前上行链路接收端 G/T，单位为 dB/K。格式示例：1.40 或 None。

        返回值：
        - None

        功能和实现思路：
        - 保存卫星接收波束在当前接收方向上的实际 G/T；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        self.current_uplink_g_over_t_db_per_k = (
            None if g_over_t_db_per_k is None else float(g_over_t_db_per_k)
        )

    def set_current_uplink_tx_gain_db(self, tx_gain_db):
        """
        写入当前上行链路发射天线增益。

        输入参数：
        - tx_gain_db: float 或 None
            当前上行链路终端发射天线增益，单位为 dB。格式示例：30.0 或 None。

        返回值：
        - None

        功能和实现思路：
        - 保存终端发射天线在当前上行方向上的增益；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        self.current_uplink_tx_gain_db = None if tx_gain_db is None else float(tx_gain_db)

    def set_current_uplink_rx_gain_db(self, rx_gain_db):
        """
        写入当前上行链路接收天线增益。

        输入参数：
        - rx_gain_db: float 或 None
            当前上行链路卫星接收波束增益，单位为 dB。格式示例：20.0 或 None。

        返回值：
        - None

        功能和实现思路：
        - 保存卫星接收波束在当前上行方向上的接收增益；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        self.current_uplink_rx_gain_db = None if rx_gain_db is None else float(rx_gain_db)

    def set_current_uplink_path_loss_db(self, path_loss_db):
        """
        写入当前上行链路路径损耗。

        输入参数：
        - path_loss_db: float 或 None
            当前上行链路路径损耗，单位为 dB。格式示例：185.0 或 None。

        返回值：
        - None

        功能和实现思路：
        - 保存使用上行频率计算得到的路径损耗；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        self.current_uplink_path_loss_db = None if path_loss_db is None else float(path_loss_db)

    def set_current_uplink_signaling_snr_db(self, snr_db):
        """
        写入上行信令链路 SNR。

        输入参数：
        - snr_db: float 或 None
            当前上行信令链路信噪比，单位为 dB。
            格式示例：6.72 或 None。

        返回值：
        - None

        功能和实现思路：
        - 保存上行信令链路预算得到的 SNR；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        self.current_uplink_signaling_snr_db = None if snr_db is None else float(snr_db)

    def set_current_uplink_signaling_eirp_dbw(self, eirp_dbw):
        """
        写入当前上行信令链路 EIRP。

        输入参数：
        - eirp_dbw: float 或 None
            当前上行信令链路 EIRP，单位为 dBW。
            格式示例：34.54 或 None。

        返回值：
        - None

        功能和实现思路：
        - 保存终端在上行信令方向上的实际 EIRP；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        self.current_uplink_signaling_eirp_dbw = None if eirp_dbw is None else float(eirp_dbw)

    def set_current_uplink_signaling_g_over_t_db_per_k(self, g_over_t_db_per_k):
        """
        写入当前上行信令链路 G/T。

        输入参数：
        - g_over_t_db_per_k: float 或 None
            当前上行信令链路接收端 G/T，单位为 dB/K。
            格式示例：1.40 或 None。

        返回值：
        - None

        功能和实现思路：
        - 保存卫星信令接收波束在当前方向上的实际 G/T；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        self.current_uplink_signaling_g_over_t_db_per_k = (
            None if g_over_t_db_per_k is None else float(g_over_t_db_per_k)
        )

    def set_current_uplink_signaling_tx_gain_db(self, tx_gain_db):
        """
        写入当前上行信令链路发射天线增益。

        输入参数：
        - tx_gain_db: float 或 None
            当前上行信令链路终端发射天线增益，单位为 dB。
            格式示例：30.0 或 None。

        返回值：
        - None

        功能和实现思路：
        - 保存终端发射信令链路时的发射增益；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        self.current_uplink_signaling_tx_gain_db = None if tx_gain_db is None else float(tx_gain_db)

    def set_current_uplink_signaling_rx_gain_db(self, rx_gain_db):
        """
        写入当前上行信令链路接收天线增益。

        输入参数：
        - rx_gain_db: float 或 None
            当前上行信令链路卫星接收天线增益，单位为 dB。
            格式示例：20.0 或 None。

        返回值：
        - None

        功能和实现思路：
        - 保存卫星信令接收波束在当前方向上的接收增益；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        self.current_uplink_signaling_rx_gain_db = None if rx_gain_db is None else float(rx_gain_db)

    def set_current_uplink_signaling_path_loss_db(self, path_loss_db):
        """
        写入当前上行信令链路路径损耗。

        输入参数：
        - path_loss_db: float 或 None
            当前上行信令链路路径损耗，单位为 dB。
            格式示例：185.0 或 None。

        返回值：
        - None

        功能和实现思路：
        - 保存使用上行信令频率计算得到的路径损耗；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        self.current_uplink_signaling_path_loss_db = None if path_loss_db is None else float(path_loss_db)

    def clear_current_uplink_result(self):
        """
        清空当前上行链路预算结果。

        输入参数：
        - 无。

        返回值：
        - None

        功能和实现思路：
        - 将当前上行 SNR、EIRP、G/T、Tx Gain、Rx Gain 和 Path Loss 全部置为 None；
        - 用于终端未接入、波束释放或后续上行链路计算失败时清理旧结果。
        """
        self.current_uplink_snr_db = None
        self.current_uplink_eirp_dbw = None
        self.current_uplink_g_over_t_db_per_k = None
        self.current_uplink_tx_gain_db = None
        self.current_uplink_rx_gain_db = None
        self.current_uplink_path_loss_db = None

    def get_antenna_set_list(self):
        """
        返回终端关联的多套天线对象列表。

        输入参数：
        - 无。

        输出参数：
        - 无。

        返回值：
        - list
            多套天线对象列表。
            返回值示例：
            [
                {
                    "tx_antenna_model": AntennaModel(...),
                    "rx_antenna_model": AntennaModel(...),
                }
            ]

        功能说明：
        - 为后续链路计算提供终端关联的全部天线套装；
        - 每一套天线包含一个发射天线对象和一个接收天线对象。

        实现思路：
        - 返回列表的浅拷贝，避免调用方直接替换终端对象内部列表。
        """
        return list(self.antenna_set_list)

    def get_tx_antenna_model_list(self):
        """
        返回终端关联的全部发射天线模型对象。

        输入参数：
        - 无。

        输出参数：
        - 无。

        返回值：
        - list
            发射天线模型对象列表。
            返回值示例：[AntennaModel(...), AntennaModel(...), AntennaModel(...)]

        功能说明：
        - 为后续上行链路预算、发射增益计算和终端能力分析提供全部发射天线模型。

        实现思路：
        - 遍历 antenna_set_list，取出每套天线中的 tx_antenna_model。
        """
        return [item["tx_antenna_model"] for item in self.antenna_set_list]

    def get_rx_antenna_model_list(self):
        """
        返回终端关联的全部接收天线模型对象。

        输入参数：
        - 无。

        输出参数：
        - 无。

        返回值：
        - list
            接收天线模型对象列表。
            返回值示例：[AntennaModel(...), AntennaModel(...), AntennaModel(...)]

        功能说明：
        - 为后续下行链路预算、接收增益计算和终端能力分析提供全部接收天线模型。

        实现思路：
        - 遍历 antenna_set_list，取出每套天线中的 rx_antenna_model。
        """
        return [item["rx_antenna_model"] for item in self.antenna_set_list]


    def get_max_eirp_dbw(self):
        """
        返回终端最大 EIRP。

        输入参数：
        - 无。

        返回值：
        - float 或 None
            终端最大 EIRP，单位 dBW。格式示例：34.54。

        功能和实现思路：
        - 为 EIRP + G/T 口径下的上行链路预算提供终端发射侧最大 EIRP；
        - 直接返回初始化阶段保存的 max_eirp_dbw；当旧配置未提供该字段时返回 None。
        """
        return self.max_eirp_dbw


    def get_max_g_over_t_db_per_k(self):
        """
        返回终端最大 G/T。

        输入参数：
        - 无。

        输出：
        - float 或 None
            终端最大 G/T，单位 dB/K。
            格式示例：9.92

        功能说明：
        - 为 EIRP + G/T 口径下的下行链路预算提供终端级最大 G/T 配置。

        实现思路：
        - 直接返回初始化阶段保存的 max_g_over_t_db_per_k；当旧配置未提供该字段时返回 None。
        """
        return self.max_g_over_t_db_per_k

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
            "FlyingTerminal(terminal_id={!r}, position={!r}, current_time={!r}, "
            "serving_satellite_id={!r}, serving_downlink_tx_beam_id={!r}, "
            "serving_uplink_rx_beam_id={!r}, is_active={!r})"
        ).format(
            self.terminal_id,
            self.position,
            self.current_time,
            self.serving_satellite_id,
            self.serving_downlink_tx_beam_id,
            self.serving_uplink_rx_beam_id,
            self.is_active,
        )

    # todo start: 测控站接入切换 - 飞行终端独立状态接口
    # 作用：提供飞行终端与测控站接入、切换和状态清理所需的统一读写接口。
    def update_fly_state(self):
        """将飞行终端与测控站的连接状态设置为已连接。"""
        self.fly_state = "CONNECTED"

    def clear_fly_state(self):
        """将飞行终端与测控站的连接状态设置为空闲。"""
        self.fly_state = "IDLE"

    def get_fly_serving_ttc_station_id(self):
        """返回当前服务测控站 ID；尚未接入时返回 None。"""
        return self.fly_serving_ttc_station_id

    def set_fly_serving_ttc_station_id(self, station_id):
        """设置当前服务测控站 ID，传入 None 时清空服务关系。"""
        self.fly_serving_ttc_station_id = self._normalize_optional_id(
            station_id,
            "ttc_station_id",
        )

    def get_fly_candidate_ttc_station_ids(self):
        """返回候选测控站 ID 列表副本。"""
        return list(self.fly_candidate_ttc_station_ids)

    def set_fly_candidate_ttc_station_ids(self, station_ids):
        """校验并写入候选测控站 ID 列表，保持原顺序并去重。"""
        if station_ids is None:
            self.fly_candidate_ttc_station_ids = []
            return

        if not isinstance(station_ids, list):
            raise ValueError("fly_candidate_ttc_station_ids 必须为 list 或 None。")

        normalized_ids = []
        seen_ids = set()
        for station_id in station_ids:
            if not isinstance(station_id, str) or not station_id:
                raise ValueError(
                    "fly_candidate_ttc_station_ids 中的元素必须是非空字符串。"
                )
            if station_id not in seen_ids:
                normalized_ids.append(station_id)
                seen_ids.add(station_id)

        self.fly_candidate_ttc_station_ids = normalized_ids

    def get_fly_current_elevation_deg(self):
        """返回当前服务测控站看向飞行终端的仰角，单位为度。"""
        return self.fly_current_elevation_deg

    def set_fly_current_elevation_deg(self, elevation_deg):
        """写入当前服务测控站看向飞行终端的仰角。"""
        if elevation_deg is None:
            self.fly_current_elevation_deg = None
            return

        self._validate_number(elevation_deg, "fly_current_elevation_deg")
        self.fly_current_elevation_deg = float(elevation_deg)

    def get_fly_current_distance_m(self):
        """返回飞行终端与当前服务测控站之间的距离，单位为米。"""
        return self.fly_current_distance_m

    def set_fly_current_distance_m(self, distance_m):
        """写入飞行终端与当前服务测控站之间的距离。"""
        if distance_m is None:
            self.fly_current_distance_m = None
            return

        self._validate_number(distance_m, "fly_current_distance_m")
        distance_m = float(distance_m)
        if distance_m < 0.0:
            raise ValueError("fly_current_distance_m 不能为负数。")
        self.fly_current_distance_m = distance_m

    def get_fly_handover_flag(self):
        """返回当前时间步是否发生测控站切换。"""
        return self.fly_handover_flag

    def set_fly_handover_flag(self, handover_flag):
        """设置当前时间步的测控站切换标志。"""
        if not isinstance(handover_flag, bool):
            raise TypeError("fly_handover_flag must be bool.")
        self.fly_handover_flag = handover_flag
    # todo end: 测控站接入切换 - 飞行终端独立状态接口
